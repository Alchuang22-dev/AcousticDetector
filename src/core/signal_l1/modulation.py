# core/signal_l1/modulation.py
from __future__ import annotations
from typing import Protocol
import numpy as np

from core.models import BeaconSymbolSequence, BeaconWaveform
from core.config import BeaconConfig


class Modulator(Protocol):
    """
    调制器接口：给定 baseband 符号序列 + 配置，生成波形；
    同时也提供解调接口（接收端使用）。
    """

    def modulate(
        self,
        seq: BeaconSymbolSequence,
        sample_rate: int,
        cfg: BeaconConfig,
    ) -> BeaconWaveform:
        ...

    def demodulate(
        self,
        signal: np.ndarray,
        sample_rate: int,
        cfg: BeaconConfig,
    ) -> BeaconSymbolSequence:
        ...


class BPSKModulator:
    """
    BPSK 调制/解调 skeleton，实现留空。
    """

    def modulate(
        self,
        seq: BeaconSymbolSequence,
        sample_rate: int,
        cfg: BeaconConfig,
    ) -> BeaconWaveform:
        ...

    def demodulate(
        self,
        signal: np.ndarray,
        sample_rate: int,
        cfg: BeaconConfig,
    ) -> BeaconSymbolSequence:
        ...


def create_modulator(cfg: BeaconConfig) -> Modulator:
    """
    根据配置创建对应的 Modulator 实例。
    """
    ...
