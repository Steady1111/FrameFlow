"""M2 自动粗剪编排：三段式（开场 / 主段 / 收尾）、时间分布、去重与可复现。

离线规则只使用可观察的画面特征与时间分布；模板中的语义偏好仅作声明，
没有可靠标签或模型结果时不伪造语义识别。
"""
from __future__ import annotations

import json
from pathlib import Path

from .common import InvalidInputError
from .contracts import validate_profile
from .recommenders import Suggestion

DEFAULT_TEMPLATE = Path(__file__).resolve().parent.parent / 'templates' / 'club.json'


def load_template(path: Path | None = None) -> dict:
    p = Path(path) if path else DEFAULT_TEMPLATE
    if not p.is_file():
        raise InvalidInputError(f'找不到剪辑模板：{p}')
    try:
        data = json.loads(p.read_text(encoding='utf-8-sig'))
    except json.JSONDecodeError as exc:
        raise InvalidInputError(f'{p} JSON 格式错误，第 {exc.lineno} 行') from exc
    if not isinstance(data, dict) or not isinstance(data.get('sections'), list):
        raise InvalidInputError('模板必须包含 sections 数组')
    return data


def _dedupe(suggestions: list[Suggestion]) -> list[Suggestion]:
    """同一素材内区间重叠时只保留高分代表，避免重复使用同一范围。"""
    by_asset: dict[str, list[Suggestion]] = {}
    for s in suggestions:
        by_asset.setdefault(s.asset_id, []).append(s)
    out: list[Suggestion] = []
    for aid, items in by_asset.items():
        items.sort(key=lambda s: (s.start_us, -s.score, s.window_id))
        kept: list[Suggestion] = []
        for s in items:
            if any(s.start_us < k.end_us and s.end_us > k.start_us for k in kept):
                continue
            kept.append(s)
        out.extend(kept)
    # 稳定排序：可信拍摄时间仅在当前资料明确提供时使用；否则按根目录与相对路径
    return sorted(out, key=lambda s: (s.relpath, s.start_us, s.window_id))


def _order_key(s: Suggestion, assets_by_id: dict[str, dict]) -> tuple:
    asset = assets_by_id.get(s.asset_id, {})
    captured = asset.get('captured_at')
    if captured is not None:
        return (int(captured), s.root_id, s.relpath, s.start_us)
    return (s.root_id, s.relpath, s.start_us)


def plan_rough(suggestions: list[Suggestion], assets_by_id: dict[str, dict],
               template: dict, config: dict, *, target_seconds: float | None = None,
               project_id: str = 'trip01') -> dict:
    """按三段式生成可复现的自动粗剪草稿。素材不足时缩短，禁止重复填充。"""
    items = _dedupe(suggestions)
    # 附加 root_id 用于稳定排序
    enriched = []
    for s in items:
        asset = assets_by_id.get(s.asset_id, {})
        enriched.append((s, asset.get('root_id', '')))
    enriched.sort(key=lambda pair: _order_key(pair[0], assets_by_id))
    items = [s for s, _ in enriched]

    sections = template.get('sections') or [
        {'name': '开场', 'target_ratio': 0.08},
        {'name': '主段', 'target_ratio': 0.84},
        {'name': '收尾', 'target_ratio': 0.08},
    ]
    if len(sections) != 3:
        raise InvalidInputError('模板必须采用开场、主段、收尾三段式')
    ratio = [float(sec.get('target_ratio', 0.0)) for sec in sections]
    total = sum(ratio) or 1.0
    ratio = [r / total for r in ratio]
    target_s = target_seconds if target_seconds is not None else template.get('target_seconds')
    target_us = int(round(float(target_s) * 1_000_000)) if target_s else None
    available = sum(s.end_us - s.start_us for s in items)
    budget_us = min(target_us, available) if target_us else available

    # 按时间轴等分桶，每桶选得分最高的一窗：保证行程分布、机位平衡、不重复
    buckets = max(1, min(len(items), int(round(budget_us / 3_000_000)) or 1))
    chosen: list[Suggestion] = []
    per_bucket = max(1, (len(items) + buckets - 1) // buckets)
    for i in range(0, len(items), per_bucket):
        group = items[i:i + per_bucket]
        best = max(group, key=lambda s: (s.score, -s.start_us, s.window_id))
        chosen.append(best)
        if budget_us and sum(c.end_us - c.start_us for c in chosen) >= budget_us:
            break

    # 三段分配：按位置比例切分，保证开场/主段/收尾都有机会出现
    n = len(chosen)
    open_n = max(1, min(n, round(n * ratio[0]))) if n else 0
    close_n = max(1, min(n - open_n, round(n * ratio[2]))) if n > open_n else 0
    main_n = n - open_n - close_n
    ranges = [('开场', 0, open_n), ('主段', open_n, open_n + main_n),
              ('收尾', open_n + main_n, n)]
    clips: list[dict] = []
    idx = 0
    for name, lo, hi in ranges:
        for s in chosen[lo:hi]:
            idx += 1
            clips.append({
                'clip_id': f'c{idx}',
                'asset_id': s.asset_id,
                'relpath': s.relpath,
                'in_us': int(s.start_us),
                'out_us': int(s.end_us),
                'locked': False,
                'origin': 'automatic',
                'section': name,
                'score': round(s.score, 4),
                'reason': f'{name}：{s.reason}',
            })
    profile = validate_profile(template.get('profile') or config.get('render', {}))
    return {
        'schema': 2,
        'project_id': project_id,
        'revision': 1,
        'profile': profile,
        'template': template.get('name', '三段式'),
        'target_seconds': target_s,
        'clips': clips,
        'sections': [{'name': name, 'count': hi - lo} for name, lo, hi in ranges],
        'semantic_recognition': False,
    }
