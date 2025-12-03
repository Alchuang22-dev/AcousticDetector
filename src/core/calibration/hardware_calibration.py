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
        pass

    def estimate_profile(self, recorded: np.ndarray, reference: np.ndarray) -> HardwareCalibrationProfile:
        """
        给定录到的校准信号和理论参考信号，估计校准参数。
        """
        if recorded.ndim != 1:
            recorded = recorded.reshape(-1)
        if reference.ndim != 1:
            reference = reference.reshape(-1)

        # 简单幅度均衡：频域除法
        ref_fft = np.fft.rfft(reference, n=len(recorded))
        rec_fft = np.fft.rfft(recorded, n=len(recorded))
        eps = 1e-8
        eq_fft = (ref_fft + eps) / (rec_fft + eps)
        eq_filter = np.fft.irfft(eq_fft, n=len(recorded)).astype(np.float32)

        # 延迟估计：互相关峰
        corr = np.correlate(recorded, reference, mode="full")
        delay_samples = int(np.argmax(corr) - len(reference) + 1)
        latency_offset_s = float(delay_samples)  # 具体采样率由调用方换算

        return HardwareCalibrationProfile(
            device_id="unknown",
            eq_filter=eq_filter,
            latency_offset_s=latency_offset_s,
            meta={"delay_samples": delay_samples},
        )

    def apply_eq(self, signal: np.ndarray, profile: HardwareCalibrationProfile) -> np.ndarray:
        """
        对信号应用 equalization 滤波。
        """
        if profile.eq_filter is None:
            return signal
        filt = profile.eq_filter
        if len(filt) > len(signal):
            filt = filt[: len(signal)]
        return np.convolve(signal, filt, mode="same")

    def compensate_latency(self, time_s: float, profile: HardwareCalibrationProfile) -> float:
        """
        对估计的 ToA / 时间进行系统延迟补偿。
        """
        return time_s - profile.latency_offset_s
