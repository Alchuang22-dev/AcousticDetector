# core/signal_l1/channel_model.py
from __future__ import annotations
from dataclasses import dataclass
from typing import Optional
import numpy as np


@dataclass
class SimpleChannelModel:
    """
    可选：用于仿真 / 校准的简易声道模型。
    包含直达路径 + 若干反射路径 + 噪声等。
    """
    sample_rate: int
    multipath_delays_s: list[float] = None
    multipath_gains: list[float] = None
    noise_std: float = 0.0

    def apply(self, signal: np.ndarray) -> np.ndarray:
        """
        把输入 signal 通过多径+噪声模型，输出模拟接收信号。
        """
        multipath_delays_s = self.multipath_delays_s or []
        multipath_gains = self.multipath_gains or []
        if len(multipath_gains) < len(multipath_delays_s):
            multipath_gains += [1.0] * (len(multipath_delays_s) - len(multipath_gains))

        max_delay_samples = int(max([0.0] + [d * self.sample_rate for d in multipath_delays_s]))
        out_len = len(signal) + max_delay_samples
        out = np.zeros(out_len, dtype=np.float32)

        # 直达路径（增益 1）
        out[: len(signal)] += signal.astype(np.float32)

        # 反射路径
        for delay_s, gain in zip(multipath_delays_s, multipath_gains):
            delay_samples = int(delay_s * self.sample_rate)
            out[delay_samples : delay_samples + len(signal)] += gain * signal

        if self.noise_std > 0:
            out += np.random.normal(0, self.noise_std, size=out.shape).astype(np.float32)

        return out
