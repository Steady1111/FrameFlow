"""离线本地规则推荐器：只消费可观察信号，不调用网络或模型。"""
from __future__ import annotations

from ..catalog import asset_id
from . import Suggestion


class LocalRuleRecommender:
    """把 window_analysis 行统一转换为候选建议；允许按配置注入外部建议替换。"""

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
            relpath = row["relpath"]
            out.append(Suggestion(
                window_id=f"{asset_id(relpath)}:{row['start_us']}",
                asset_id=asset_id(relpath),
                relpath=relpath,
                start_us=int(row["start_us"]),
                end_us=int(row["end_us"]),
                score=score,
                reason=row.get("reason") or "本地规则推荐",
            ))
        # 稳定排序：按来源相对路径与起点，不依赖不可靠的跨设备拍摄时间
        return sorted(out, key=lambda s: (s.relpath, s.start_us))
