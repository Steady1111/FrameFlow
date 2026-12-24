"""推荐器抽象接口：业务编排只依赖此接口，不感知本地规则或外部模型。"""
from __future__ import annotations

from abc import ABC, abstractmethod

from . import Suggestion


class BaseRecommender(ABC):
    name = "base"

    @abstractmethod
    def recommend(self, windows: list[dict], config: dict) -> list[Suggestion]:
        """输入统一分析窗口，输出按可信顺序排列的建议。"""


class RuleBasedRecommender(BaseRecommender):
    name = "local_rules"

    def recommend(self, windows: list[dict], config: dict) -> list[Suggestion]:
        from .local_rules import LocalRuleRecommender
        return LocalRuleRecommender().recommend(windows, config)
