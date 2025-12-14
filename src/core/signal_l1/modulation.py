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


class QPSKModulator:
    """
    Simple QPSK: pack two symbols into I/Q branches.
    """

    def modulate(
        self,
        seq: BeaconSymbolSequence,
        sample_rate: int,
        cfg: BeaconConfig,
    ) -> BeaconWaveform:
        symbols = seq.symbols.astype(np.float32)
        if len(symbols) % 2 == 1:
            symbols = np.concatenate([symbols, [1.0]]).astype(np.float32)

        i_stream = symbols[0::2]
        q_stream = symbols[1::2]
        samples_per_symbol = max(1, int(sample_rate / seq.symbol_rate))
        i_bb = np.repeat(i_stream, samples_per_symbol)
        q_bb = np.repeat(q_stream, samples_per_symbol)

        t = np.arange(len(i_bb)) / sample_rate
        carrier = np.exp(1j * 2 * np.pi * cfg.carrier_freq * t)
        waveform_c = cfg.amplitude * (i_bb + 1j * q_bb) * carrier
        waveform = np.real(waveform_c).astype(np.float32)

        return BeaconWaveform(
            samples=waveform,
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
        carrier = np.exp(-1j * 2 * np.pi * cfg.carrier_freq * t)
        baseband = signal.astype(np.complex64) * carrier

        num_symbols = len(baseband) // samples_per_symbol
        i_vals = []
        q_vals = []
        for i in range(num_symbols):
            start = i * samples_per_symbol
            end = start + samples_per_symbol
            seg = baseband[start:end]
            i_val = np.sign(np.real(seg).mean())
            q_val = np.sign(np.imag(seg).mean())
            i_vals.append(1.0 if i_val == 0 else i_val)
            q_vals.append(1.0 if q_val == 0 else q_val)

        symbols = []
        for i_val, q_val in zip(i_vals, q_vals):
            symbols.extend([i_val, q_val])
        return BeaconSymbolSequence(
            symbols=np.array(symbols, dtype=np.float32),
            symbol_rate=cfg.symbol_rate,
            code_type=cfg.code_type,
            beacon_id=cfg.beacon_id,
        )


class BinaryFSKModulator:
    """
    Two-tone binary FSK for robustness under narrowband interference.
    """

    def __init__(self, tone_separation: float = 800.0):
        self.tone_separation = tone_separation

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
        f0 = cfg.carrier_freq - self.tone_separation / 2
        f1 = cfg.carrier_freq + self.tone_separation / 2
        freq = np.where(baseband > 0, f1, f0)
        waveform = cfg.amplitude * np.cos(2 * np.pi * freq * t)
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
        num_symbols = len(signal) // samples_per_symbol
        symbols = []
        f0 = cfg.carrier_freq - self.tone_separation / 2
        f1 = cfg.carrier_freq + self.tone_separation / 2
        t = np.arange(samples_per_symbol) / sample_rate
        ref0 = np.cos(2 * np.pi * f0 * t)
        ref1 = np.cos(2 * np.pi * f1 * t)
        for i in range(num_symbols):
            start = i * samples_per_symbol
            end = start + samples_per_symbol
            seg = signal[start:end]
            p0 = float(np.dot(seg, ref0))
            p1 = float(np.dot(seg, ref1))
            symbols.append(1.0 if p1 >= p0 else -1.0)
        return BeaconSymbolSequence(
            symbols=np.array(symbols, dtype=np.float32),
            symbol_rate=cfg.symbol_rate,
            code_type=cfg.code_type,
            beacon_id=cfg.beacon_id,
        )


def create_modulator(cfg: BeaconConfig) -> Modulator:
    """
    根据配置创建对应的 Modulator 实例。
    """
    mod = cfg.modulation.lower()
    if mod == "bpsk":
        return BPSKModulator()
    if mod == "qpsk":
        return QPSKModulator()
    if mod == "fsk":
        return BinaryFSKModulator()
    raise NotImplementedError(f"Unsupported modulation: {cfg.modulation}")
