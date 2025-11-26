# core/calibration/hardware_calibration.py
from __future__ import annotations
from dataclasses import dataclass
from typing import Dict
import numpy as np


@dataclass
class HardwareCalibrationProfile:
    """
    设备级校准信息：
    - 频率响应补偿（equalization filter）
    - 系统延迟 offset
    """
    device_id: str
    eq_filter: np.ndarray | None = None
    latency_offset_s: float = 0.0
    meta: Dict = None


class HardwareCalibrator:
    """
    用于估计和应用硬件校准信息。
    """

    def __init__(self):
        ...

    def estimate_profile(self, recorded: np.ndarray, reference: np.ndarray) -> HardwareCalibrationProfile:
        """
        给定录到的校准信号和理论参考信号，估计校准参数。
        """
        ...

    def apply_eq(self, signal: np.ndarray, profile: HardwareCalibrationProfile) -> np.ndarray:
        """
        对信号应用 equalization 滤波。
        """
        ...

    def compensate_latency(self, time_s: float, profile: HardwareCalibrationProfile) -> float:
        """
        对估计的 ToA / 时间进行系统延迟补偿。
        """
        ...
