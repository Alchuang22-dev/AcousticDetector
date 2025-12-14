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
        self.last_template: np.ndarray | None = None

    def build_template(self, beacon: BeaconWaveform) -> np.ndarray:
        """
        根据已知 beacon 波形构造匹配滤波模板。
        """
        tpl = beacon.samples.astype(np.float32)
        energy = np.linalg.norm(tpl) + 1e-12
        tpl_norm = (tpl / energy)[::-1]  # 反转做相关
        self.last_template = tpl_norm
        return tpl_norm

    def apply(
        self,
        received: np.ndarray,
        template: np.ndarray,
    ) -> MatchedFilterResult:
        """
        对接收信号进行匹配滤波 / 相关计算。
        """
        tpl = template if template is not None else self.last_template
        if tpl is None:
            raise ValueError("MatchedFilter template is None. Call build_template first.")

        corr = np.correlate(received.astype(np.float32), tpl, mode="full")
        lag_samples = np.arange(-(len(tpl) - 1), len(received))
        return MatchedFilterResult(correlation=corr, lag_samples=lag_samples)
