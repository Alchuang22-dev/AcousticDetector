# core/signal_l1/beacon.py
from __future__ import annotations
from dataclasses import dataclass
from typing import Tuple

import numpy as np

from core.config import BeaconConfig
from core.models import BeaconSymbolSequence, BeaconWaveform


def _generate_m_sequence(length: int, seed: int) -> np.ndarray:
    """
    Simple LFSR-based m-sequence generator for common lengths (2^m - 1).
    Falls back to a seeded PN if length is not supported.
    """
    length_to_taps: dict[int, Tuple[int, ...]] = {
        31: (5, 2),
        63: (6, 1),
        127: (7, 1),
        255: (8, 6, 5, 4),
        511: (9, 5),
        1023: (10, 3),
    }
    taps = length_to_taps.get(length)
    if taps is None or length <= 0:
        rng = np.random.default_rng(seed)
        return (rng.integers(0, 2, size=length) * 2 - 1).astype(np.float32)

    m = int(np.log2(length + 1))
    mask = (1 << m) - 1
    state = (seed & mask) or 1
    seq = []
    for _ in range(length):
        bit = state & 0x1
        seq.append(bit * 2 - 1)
        feedback = 0
        for t in taps:
            feedback ^= (state >> (t - 1)) & 0x1
        state = (state >> 1) | (feedback << (m - 1))
    return np.array(seq, dtype=np.float32)


def _generate_gold_code(length: int, seed: int) -> np.ndarray:
    """
    Very small Gold code construction: XOR/ sign of two different m-sequences.
    """
    seq_a = _generate_m_sequence(length, seed)
    seq_b = _generate_m_sequence(length, seed + 17)
    gold = np.sign(seq_a * seq_b)
    gold[gold == 0] = 1
    return gold.astype(np.float32)


def _generate_orthogonal_tones(num: int, base_freq: float, spacing: float) -> np.ndarray:
    """
    Simple orthogonal set using different tone offsets (+/- spacing).
    """
    freqs = [base_freq + (i - num // 2) * spacing for i in range(num)]
    return np.array(freqs, dtype=np.float32)


@dataclass
class BeaconDesign:
    """
    封装 beacon 设计相关操作：
    - 生成码序列（header/body/footer）
    - 组装完整 baseband 序列
    - 调制为带通 waveform（交给 modulation 层处理）
    """
    cfg: BeaconConfig

    def generate_header_symbols(self) -> np.ndarray:
        """
        生成用于同步的头部符号序列。
        """
        rng = np.random.default_rng(self.cfg.beacon_id + 1)
        symbols = rng.integers(0, 2, size=self.cfg.header_symbols) * 2 - 1
        return symbols.astype(np.float32)

    def generate_body_symbols(self) -> np.ndarray:
        """
        生成主体编码符号（PN码 / M序列 /Gold码等）。
        """
        if self.cfg.code_type == "m_sequence":
            return _generate_m_sequence(self.cfg.code_length, self.cfg.beacon_id + 100)
        if self.cfg.code_type == "gold":
            return _generate_gold_code(self.cfg.code_length, self.cfg.beacon_id + 100)
        rng = np.random.default_rng(self.cfg.beacon_id + 123)
        symbols = rng.integers(0, 2, size=self.cfg.code_length) * 2 - 1
        return symbols.astype(np.float32)

    def generate_footer_symbols(self) -> np.ndarray:
        """
        生成用于结束标识的尾部符号序列。
        """
        rng = np.random.default_rng(self.cfg.beacon_id + 200)
        symbols = rng.integers(0, 2, size=self.cfg.footer_symbols) * 2 - 1
        return symbols.astype(np.float32)

    def build_symbol_sequence(self) -> BeaconSymbolSequence:
        """
        组装最终的符号序列（header + body + footer）。
        """
        header = self.generate_header_symbols()
        body = self.generate_body_symbols()
        footer = self.generate_footer_symbols()
        seq = np.concatenate([header, body, footer]).astype(np.float32)
        return BeaconSymbolSequence(
            symbols=seq,
            symbol_rate=self.cfg.symbol_rate,
            code_type=self.cfg.code_type,
            beacon_id=self.cfg.beacon_id,
        )

    def build_waveform(
        self,
        sample_rate: int,
    ) -> BeaconWaveform:
        """
        使用 modulation 层把符号序列调制为带通波形。
        """
        from .modulation import create_modulator  # 延迟导入避免循环

        seq = self.build_symbol_sequence()
        # 若配置了正交索引，可在此调整载频/码型实现简易频分正交
        if self.cfg.orthogonal_index is not None:
            spacing = 800.0
            seq.meta = {"orthogonal_index": self.cfg.orthogonal_index} if hasattr(seq, "meta") else {}
            self.cfg.carrier_freq = self.cfg.carrier_freq + self.cfg.orthogonal_index * spacing
        modulator = create_modulator(self.cfg)
        wave = modulator.modulate(seq, sample_rate, self.cfg)

        # 前后保护间隔（静默）
        guard_samples = int(self.cfg.guard_interval_s * sample_rate)
        if guard_samples > 0:
            padding = np.zeros(guard_samples, dtype=np.float32)
            samples = np.concatenate([padding, wave.samples, padding])
        else:
            samples = wave.samples

        duration_s = len(samples) / sample_rate
        return BeaconWaveform(
            samples=samples.astype(np.float32),
            sample_rate=sample_rate,
            beacon_id=self.cfg.beacon_id,
            duration_s=duration_s,
            meta={
                "symbol_rate": self.cfg.symbol_rate,
                "code_length": len(seq.symbols),
                "carrier_freq": self.cfg.carrier_freq,
            },
        )
