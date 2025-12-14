# core/ranging_algorithms/beepbeep_like.py
from __future__ import annotations

from ..config import SPEED_OF_SOUND_DEFAULT
from ..models import ProbeSignal, RawRecording, RangingResult
from . import RangingAlgorithm


class BeepBeepLikeAlgorithm:
    """
    BeepBeep 风格的双向测距算法。
    这里先只保留接口和构造参数，具体实现后填。
    """

    name: str = "beepbeep_like"

    def __init__(self, search_window_samples: int = 5000, speed_of_sound: float = SPEED_OF_SOUND_DEFAULT):
        self.search_window_samples = search_window_samples
        self.speed_of_sound = speed_of_sound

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
        填入 BeepBeep 双向 ToF 的具体实现。
        """
        t_a1 = rec_anchor_phase1.start_time_monotonic
        t_t1 = rec_target_phase1.start_time_monotonic
        t_a2 = rec_anchor_phase2.start_time_monotonic
        t_t2 = rec_target_phase2.start_time_monotonic

        round_trip_1 = abs(t_t1 - t_a1)
        round_trip_2 = abs(t_a2 - t_t2)
        tof = max((round_trip_1 + round_trip_2) / 2.0, 0.0) / 2.0
        distance_m = tof * self.speed_of_sound

        return RangingResult(
            distance_m=distance_m,
            algorithm=self.name,
            quality=1.0,
            extra={
                "round_trip_anchor_to_target": round_trip_1,
                "round_trip_target_to_anchor": round_trip_2,
            },
        )
