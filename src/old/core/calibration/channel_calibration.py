# core/calibration/channel_calibration.py
from __future__ import annotations
from dataclasses import dataclass
from typing import Dict
import numpy as np


@dataclass
class ChannelCalibrationProfile:
    """
    环境/声道校准信息：
    - 估计声速（temperature/humidity）
    - 近场/远场损耗模型参数
    - 简易 RIR 特征（可选）
    """
    environment_id: str
    sound_speed: float = 343.0
    meta: Dict = None


class ChannelCalibrator:
    """
    用于估计 / 调整环境相关参数（声速等）。
    """

    def __init__(self):
        pass

    def estimate_profile(
        self,
        known_distance_m: float,
        measured_time_s: float,
    ) -> ChannelCalibrationProfile:
        """
        根据已知距离和测得 ToF 估计声速。
        """
        if measured_time_s <= 0:
            sound_speed = 343.0
        else:
            sound_speed = known_distance_m / measured_time_s
        return ChannelCalibrationProfile(
            environment_id="default_env",
            sound_speed=float(sound_speed),
            meta={"known_distance_m": known_distance_m, "measured_time_s": measured_time_s},
        )

    def adjust_distance(
        self,
        distance_m: float,
        profile: ChannelCalibrationProfile,
    ) -> float:
        """
        根据环境 profile 对距离进行微调。
        """
        return distance_m * (profile.sound_speed / 343.0)
