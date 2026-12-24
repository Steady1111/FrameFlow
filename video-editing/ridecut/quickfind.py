"""快速补找镜头：按播放位置定位附近未入选、待复核与同组候选，避免重看全部原片。"""
from __future__ import annotations

import csv
import json
from contextlib import closing
from pathlib import Path

from .catalog import get_media, open_catalog
from .common import InvalidInputError


def nearby_candidates(work: Path, at_us: int, radius_us: int = 30_000_000,
                      limit: int = 40) -> dict:
    """输入当前草稿播放位置（整数微秒），返回附近可补入窗口与同组候选。"""
    if type(at_us) is not int or at_us < 0:
        raise InvalidInputError('at_us 必须是非负整数微秒')
    work = Path(work)
    draft_path = work / 'draft.json'
    draft = json.loads(draft_path.read_text(encoding='utf-8-sig')) if draft_path.is_file() else {}
    selected = {(c['asset_id'], c['in_us'], c['out_us']) for c in draft.get('clips', [])}
    csv_path = work / 'review' / 'r001' / 'review.csv'
    if not csv_path.is_file():
        raise InvalidInputError('未找到 review.csv，请先执行 selects')
    with csv_path.open(encoding='utf-8-sig', newline='') as f:
        rows = list(csv.DictReader(f))
    # 按当前草稿时间轴换算到原片位置：优先匹配当前所在 clip，否则按全片时间偏移近似
    center = at_us
    anchor_clip = None
    cursor = 0
    for c in draft.get('clips', []):
        dur = c['out_us'] - c['in_us']
        if cursor <= at_us < cursor + dur:
            anchor_clip = c
            center = c['in_us'] + (at_us - cursor)
            break
        cursor += dur
    siblings = {r['group_id'] for r in rows if anchor_clip
                and r['asset_id'] == anchor_clip['asset_id']
                and int(r['start_us']) == anchor_clip['in_us'] and r['group_id']}
    with closing(open_catalog(work)) as db:
        assets = {m['asset_id']: m for m in get_media(db)}
    scored: list[dict] = []
    for r in rows:
        start, end = int(r['start_us']), int(r['end_us'])
        key = (r['asset_id'], start, end)
        if key in selected:
            continue
        dist = abs(start - center)
        same_group = bool(r['group_id'] and r['group_id'] in siblings)
        if dist > radius_us and not same_group:
            continue
        asset = assets.get(r['asset_id'], {})
        scored.append({
            'window_id': r['window_id'],
            'asset_id': r['asset_id'],
            'relpath': r['relpath'],
            'start_us': start,
            'end_us': end,
            'status': r['status'],
            'reason': r['reason'],
            'score': float(r['score'] or 0),
            'group_id': r['group_id'] or '',
            'distance_us': dist,
            'same_group': same_group,
            'duration_us': asset.get('duration_us'),
        })
    scored.sort(key=lambda x: (not x['same_group'], x['distance_us'], -x['score']))
    return {
        'at_us': at_us,
        'source_us': center,
        'anchor_clip': anchor_clip or {},
        'radius_us': radius_us,
        'total': len(scored),
        'candidates': scored[:limit],
    }
