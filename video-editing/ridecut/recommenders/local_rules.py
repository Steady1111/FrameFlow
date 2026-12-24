"""离线本地规则推荐器：只消费可观察信号，不调用网络或模型。"""
from __future__ import annotations

from . import Suggestion
from .base import BaseRecommender


class LocalRuleRecommender(BaseRecommender):
    """把统一分析窗口转换为候选建议；只消费可观察信号，不调用网络或模型。"""

    name = "local_rules"

    def recommend(self, windows: list[dict], config: dict) -> list[Suggestion]:
        scoring = config.get("scoring", {})
        threshold = scoring.get("review_score", 0.22)
        out: list[Suggestion] = []
        for row in windows:
            if row.get("status") != "selected":
                continue
            score = float(row.get("score") or 0.0)
            if score < threshold:
                continue
            aid = row.get('asset_id') or ''
            out.append(Suggestion(
                window_id=row.get('window_id') or f"{aid}:{row['start_us']}",
                asset_id=aid,
                relpath=row['relpath'],
                start_us=int(row['start_us']),
                end_us=int(row['end_us']),
                score=score,
                reason=row.get("reason") or "本地规则推荐",
                root_id=row.get('root_id', ''),
            ))
        # 稳定排序：按来源相对路径与起点，不依赖不可靠的跨设备拍摄时间
        return sorted(out, key=lambda s: (s.relpath, s.start_us))
