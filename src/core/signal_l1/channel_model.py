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
        ...
