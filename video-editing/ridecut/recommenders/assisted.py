"""外部辅助建议校验：只接受受控的素材身份与绝对微秒范围，拒绝原片路径与跨项目引用。"""
from __future__ import annotations

from ..common import FrameFlowError
from ..contracts import check_range, check_us
from . import Suggestion
from .base import BaseRecommender, RuleBasedRecommender


class AssistedRecommender(BaseRecommender):
    """外部建议必须通过严格校验；任何无效项被拒绝并记录原因，失败时降级本地规则。"""

    name = "assisted"

    def __init__(self, suggestions: list[dict], project_id: str,
                 assets_by_id: dict[str, dict], fallback: bool = True):
        self.suggestions = suggestions
        self.project_id = project_id
        self.assets_by_id = assets_by_id
        self.fallback = fallback
        self.rejected: list[dict] = []

    def recommend(self, windows: list[dict], config: dict) -> list[Suggestion]:
        out: list[Suggestion] = []
        for i, item in enumerate(self.suggestions, 1):
            label = f"辅助建议第 {i} 项"
            try:
                if not isinstance(item, dict):
                    raise ValueError('必须是 JSON 对象')
                if item.get('schema', 2) != 2:
                    raise ValueError('不支持的 schema')
                if item.get('project_id') != self.project_id:
                    raise ValueError('跨项目或活动编号不匹配')
                if any(k in item for k in ('source', 'path', 'relpath', 'file')):
                    raise ValueError('不得直接指定原片路径')
                aid = item.get('asset_id')
                if not isinstance(aid, str) or aid not in self.assets_by_id:
                    raise ValueError('素材身份无效或不属于当前项目')
                asset = self.assets_by_id[aid]
                start, end = check_range(item.get('in_us'), item.get('out_us'),
                                         asset['duration_us'], label)
                check_us(item.get('window_us', start), label + '.window_us')
                out.append(Suggestion(
                    window_id=item.get('window_id') or f"{aid}:{start}",
                    asset_id=aid,
                    relpath=asset['relpath'],
                    start_us=start,
                    end_us=end,
                    score=float(item.get('score') or 0.0),
                    reason=str(item.get('reason') or '外部辅助建议'),
                    root_id=asset.get('root_id', ''),
                ))
            except (ValueError, TypeError, KeyError, FrameFlowError) as exc:
                self.rejected.append({'index': i, 'reason': str(exc)})
        if not out and self.fallback:
            out = RuleBasedRecommender().recommend(windows, config)
            self.rejected.append({'index': 0, 'reason': '无有效辅助建议，已降级本地规则'})
        return out
