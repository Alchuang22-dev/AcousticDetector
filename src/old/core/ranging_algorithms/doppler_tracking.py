# core/ranging_algorithms/doppler_tracking.py
from __future__ import annotations

from typing import List
from ..models import RangingResult
from . import RangingAlgorithm


class DopplerTrackingAlgorithm:
    """
    用于高刷新率场景：结合多帧测距结果进行轨迹/速度估计。
    这里只定义接口。
    """

    name: str = "doppler_tracking"

    def __init__(self, smoothing_window: int = 5):
        self.smoothing_window = max(1, smoothing_window)

    def estimate_track(
        self,
        results: List[RangingResult],
    ) -> dict:
        """
        TODO: 输入一段时间内的测距结果，输出轨迹/速度等信息。
        返回值结构可在实现时再细化。
        """
        if len(results) < 2:
            return {"velocity_m_s": 0.0, "samples": len(results)}

        results_sorted = sorted(results, key=lambda r: r.timestamp)
        velocities = []
        for prev, curr in zip(results_sorted[:-1], results_sorted[1:]):
            dt = curr.timestamp - prev.timestamp
            if dt <= 0:
                continue
            velocities.append((curr.distance_m - prev.distance_m) / dt)

        if not velocities:
            return {"velocity_m_s": 0.0, "samples": len(results)}

        window = velocities[-self.smoothing_window :]
        avg_v = sum(window) / len(window)
        return {
            "velocity_m_s": avg_v,
            "last_velocity_m_s": velocities[-1],
            "samples": len(results),
        }
