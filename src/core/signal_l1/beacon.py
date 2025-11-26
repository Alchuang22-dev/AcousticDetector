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
        ...

    def generate_body_symbols(self) -> np.ndarray:
        """
        生成主体编码符号（PN码 / M序列 /Gold码等）。
        """
        ...

    def generate_footer_symbols(self) -> np.ndarray:
        """
        生成用于结束标识的尾部符号序列。
        """
        ...

    def build_symbol_sequence(self) -> BeaconSymbolSequence:
        """
        组装最终的符号序列（header + body + footer）。
        """
        ...

    def build_waveform(
        self,
        sample_rate: int,
    ) -> BeaconWaveform:
        """
        使用 modulation 层把符号序列调制为带通波形。
        """
        ...
