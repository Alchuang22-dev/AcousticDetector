# core/ranging_algorithms/twoway_tof.py
from __future__ import annotations

from ..models import ProbeSignal, RawRecording, RangingResult
from . import RangingAlgorithm


class TwoWayToFAlgorithm:
    """
    经典双向往返时间（Two-way Time-of-Flight）测距算法。
    """

    name: str = "two_way_tof"

    def __init__(self):
        ...

    def estimate(
        self,
        probe: ProbeSignal,
        rec_anchor: RawRecording,
        rec_target: RawRecording,
        meta: dict | None = None,
    ) -> RangingResult:
        """
        TODO: 根据往返时间和双方处理延迟估计距离。
        """
        
