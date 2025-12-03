# core/signal_l1/beacon.py
from __future__ import annotations
from dataclasses import dataclass
from typing import Tuple

import numpy as np

from core.config import BeaconConfig
from core.models import BeaconSymbolSequence, BeaconWaveform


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
        rng = np.random.default_rng(self.cfg.beacon_id + 100)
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
