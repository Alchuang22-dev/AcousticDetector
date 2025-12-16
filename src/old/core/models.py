# core/models.py
from __future__ import annotations
from dataclasses import dataclass, field
from typing import Dict, List
import time
import uuid
import numpy as np


@dataclass
class BeaconSymbolSequence:
    """
    Baseband 码序列（符号序列），例如 ±1, complex symbols 等。
    """
    symbols: np.ndarray  # 1D array (float or complex)
    symbol_rate: float   # symbols per second
    code_type: str = "pn"
    beacon_id: int = 0


@dataclass
class BeaconWaveform:
    """
    已调制后的带通波形（用来直接播放）。
    """
    samples: np.ndarray     # time-domain waveform, float32
    sample_rate: int
    beacon_id: int
    duration_s: float
    meta: Dict = field(default_factory=dict)


@dataclass
class ProbeSignal:
    """保留最简单的 probe（chirp / MLS）描述。"""
    samples: np.ndarray
    sample_rate: int
    name: str = "probe"


@dataclass
class RawRecording:
    """一次录音的原始数据。"""
    samples: np.ndarray
    sample_rate: int
    start_time_monotonic: float
    device_role: str = "unknown"  # "anchor" / "target"
    meta: Dict = field(default_factory=dict)


@dataclass
class DetectionCandidate:
    """
    检测出的一个候选到达路径（包含多径信息）。
    """
    sample_index: int
    time_offset_s: float
    metric_value: float     # 比如 correlation peak height
    is_direct_path: bool = False
    extra: Dict = field(default_factory=dict)


@dataclass
class DetectionResult:
    """
    接收端检测的结果，可能包含多个候选路径。
    """
    beacon_id: int
    candidates: List[DetectionCandidate] = field(default_factory=list)
    chosen_index: int | None = None       # 选中的候选下标
    quality_score: float = 0.0            # 总体质量评估
    meta: Dict = field(default_factory=dict)


@dataclass
class RangingResult:
    """单次测距结果。"""
    distance_m: float
    algorithm: str
    timestamp: float = field(default_factory=time.time)
    quality: float = 0.0
    extra: Dict = field(default_factory=dict)


@dataclass
class MeasurementSession:
    """一个测距会话。"""
    session_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    role: str = "anchor"
    scenario: str = "open_space"
    results: List[RangingResult] = field(default_factory=list)
    recordings: List[RawRecording] = field(default_factory=list)
