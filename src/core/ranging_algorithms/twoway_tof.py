# core/ranging_algorithms/twoway_tof.py
from __future__ import annotations

from ..config import SPEED_OF_SOUND_DEFAULT
from ..models import ProbeSignal, RawRecording, RangingResult
from . import RangingAlgorithm


class TwoWayToFAlgorithm:
    """
    经典双向往返时间（Two-way Time-of-Flight）测距算法。
    """

    name: str = "two_way_tof"

    def __init__(self, speed_of_sound: float = SPEED_OF_SOUND_DEFAULT):
        self.speed_of_sound = speed_of_sound

    def estimate(
        self,
        probe: ProbeSignal,
        rec_anchor: RawRecording,
        rec_target: RawRecording,
        meta: dict | None = None,
    ) -> RangingResult:
        """
        根据往返时间和双方处理延迟估计距离。
        """
        meta = meta or {}
        turnaround_s = float(meta.get("turnaround_s", 0.0))

        t_anchor = rec_anchor.start_time_monotonic
        t_target = rec_target.start_time_monotonic
        t_round = abs(t_target - t_anchor)
        tof = max(t_round - turnaround_s, 0.0) / 2.0
        distance_m = tof * self.speed_of_sound

        return RangingResult(
            distance_m=distance_m,
            algorithm=self.name,
            quality=1.0,
            extra={"turnaround_s": turnaround_s, "t_round": t_round},
        )
