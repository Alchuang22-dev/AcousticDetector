# core/ranging_algorithms/beepbeep_like.py
from __future__ import annotations

from ..models import ProbeSignal, RawRecording, RangingResult
from . import RangingAlgorithm


class BeepBeepLikeAlgorithm:
    """
    BeepBeep 风格的双向测距算法。
    这里先只保留接口和构造参数，具体实现后填。
    """

    name: str = "beepbeep_like"

    def __init__(self, search_window_samples: int = 5000):
        self.search_window_samples = search_window_samples

    def estimate(
        self,
        probe_anchor: ProbeSignal,
        probe_target: ProbeSignal,
        rec_anchor_phase1: RawRecording,
        rec_target_phase1: RawRecording,
        rec_anchor_phase2: RawRecording,
        rec_target_phase2: RawRecording,
    ) -> RangingResult:
        """
        估计一次测距结果。
        TODO: 填入 BeepBeep 双向 ToF 的具体实现。
        """
        
