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

    def __init__(self):
        ...

    def estimate_track(
        self,
        results: List[RangingResult],
    ) -> dict:
        """
        TODO: 输入一段时间内的测距结果，输出轨迹/速度等信息。
        返回值结构可在实现时再细化。
        """
        ...
