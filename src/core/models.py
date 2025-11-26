# core/models.py
from dataclasses import dataclass, field
from typing import Dict, List, Optional
import time
import uuid
import numpy as np


@dataclass
class ProbeSignal:
    """探测信号（chirp / MLS 等）"""
    samples: np.ndarray
    sample_rate: int
    name: str = "probe"


@dataclass
class RawRecording:
    """一次录音的原始数据"""
    samples: np.ndarray
    sample_rate: int
    start_time_monotonic: float
    device_role: str = "unknown"  # "anchor" / "target"
    meta: Dict = field(default_factory=dict)


@dataclass
class RangingResult:
    """单次测距结果"""
    distance_m: float
    algorithm: str
    timestamp: float = field(default_factory=time.time)
    quality: float = 0.0
    extra: Dict = field(default_factory=dict)


@dataclass
class MeasurementSession:
    """一个测距会话，用于多次测距/运动测试"""
    session_id: str = field(default_factory=lambda: str(uuid.uuid4()))
    role: str = "anchor"
    scenario: str = "open_space"
    results: List[RangingResult] = field(default_factory=list)
    recordings: List[RawRecording] = field(default_factory=list)
