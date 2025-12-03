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
        symbols = seq.symbols.astype(np.float32)
        samples_per_symbol = max(1, int(sample_rate / seq.symbol_rate))
        baseband = np.repeat(symbols, samples_per_symbol)

        t = np.arange(len(baseband)) / sample_rate
        carrier = np.cos(2 * np.pi * cfg.carrier_freq * t)
        waveform = cfg.amplitude * baseband * carrier

        return BeaconWaveform(
            samples=waveform.astype(np.float32),
            sample_rate=sample_rate,
            beacon_id=seq.beacon_id,
            duration_s=len(waveform) / sample_rate,
            meta={
                "samples_per_symbol": samples_per_symbol,
                "carrier_freq": cfg.carrier_freq,
                "symbol_rate": seq.symbol_rate,
            },
        )

    def demodulate(
        self,
        signal: np.ndarray,
        sample_rate: int,
        cfg: BeaconConfig,
    ) -> BeaconSymbolSequence:
        samples_per_symbol = max(1, int(sample_rate / cfg.symbol_rate))
        t = np.arange(len(signal)) / sample_rate
        carrier = np.cos(2 * np.pi * cfg.carrier_freq * t)
        baseband = signal * carrier

        num_symbols = len(baseband) // samples_per_symbol
        sym_vals = []
        for i in range(num_symbols):
            start = i * samples_per_symbol
            end = start + samples_per_symbol
            sym_vals.append(np.sign(baseband[start:end].mean()))
        symbols = np.array(sym_vals, dtype=np.float32)
        symbols[symbols == 0] = 1  # 将0视为正

        return BeaconSymbolSequence(
            symbols=symbols,
            symbol_rate=cfg.symbol_rate,
            code_type=cfg.code_type,
            beacon_id=cfg.beacon_id,
        )


def create_modulator(cfg: BeaconConfig) -> Modulator:
    """
    根据配置创建对应的 Modulator 实例。
    """
    if cfg.modulation.lower() == "bpsk":
        return BPSKModulator()
    raise NotImplementedError(f"Unsupported modulation: {cfg.modulation}")
