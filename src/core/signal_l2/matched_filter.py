# core/signal_l2/matched_filter.py
from __future__ import annotations
from dataclasses import dataclass
import numpy as np

from core.models import BeaconWaveform


@dataclass
class MatchedFilterResult:
    correlation: np.ndarray
    lag_samples: np.ndarray


class MatchedFilter:
    """
    匹配滤波 / 相关层：用于对接收信号做 matched filtering。
    """

    def __init__(self):
        ...

    def build_template(self, beacon: BeaconWaveform) -> np.ndarray:
        """
        根据已知 beacon 波形构造匹配滤波模板。
        """
        ...

    def apply(
        self,
        received: np.ndarray,
        template: np.ndarray,
    ) -> MatchedFilterResult:
        """
        对接收信号进行匹配滤波 / 相关计算。
        """
        ...
