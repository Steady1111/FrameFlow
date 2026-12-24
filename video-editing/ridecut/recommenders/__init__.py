"""候选建议统一封装：本地规则与未来模型实现同一接口，编排层只消费 Suggestion。"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class Suggestion:
    window_id: str
    asset_id: str
    relpath: str
    start_us: int
    end_us: int
    score: float
    reason: str
    root_id: str = ""


class Recommender(Protocol):
    def recommend(self, windows: list[dict], config: dict) -> list[Suggestion]: ...


def recommend(windows: list[dict], config: dict, engine: Recommender | None = None) -> list[Suggestion]:
    from .base import RuleBasedRecommender
    return (engine or RuleBasedRecommender()).recommend(windows, config)


from .base import BaseRecommender, RuleBasedRecommender
from .assisted import AssistedRecommender

__all__ = ["Suggestion", "Recommender", "recommend",
           "BaseRecommender", "RuleBasedRecommender", "AssistedRecommender"]
