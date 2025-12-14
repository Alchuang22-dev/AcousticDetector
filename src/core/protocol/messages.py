# core/protocol/messages.py
from __future__ import annotations
from dataclasses import dataclass, field
from typing import Literal, Optional, Dict, List

from core.models import DetectionResult, DetectionCandidate


MsgType = Literal[
    "HELLO",
    "CONFIG_SYNC",
    "CYCLE_START",
    "EMIT_SCHEDULE",
    "DETECTION_REPORT",
    "RANGING_RESULT",
    "ACK",
    "NACK",
    "HEARTBEAT",
]


@dataclass
class BaseMessage:
    msg_type: MsgType
    session_id: str
    cycle_id: int
    sender_role: Literal["anchor", "target"]
    timestamp_monotonic_s: float | None = None
    meta: Dict = field(default_factory=dict)


@dataclass
class HelloMessage(BaseMessage):
    peer_name: str = ""
    capabilities: Dict = field(default_factory=dict)


@dataclass
class ConfigSyncMessage(BaseMessage):
    beacon_config_hash: str = ""
    detection_config_hash: str = ""
    quality_config_hash: str = ""
    beacon_id: int | None = None
    code_type: str | None = None
    code_length: int | None = None
    carrier_freq: float | None = None
    symbol_rate: float | None = None


@dataclass
class CycleStartMessage(BaseMessage):
    """
    用于标记一个新 cycle 的开始（控制面）。
    """
    deadline_ms: int = 50
    guard_time_ms: int = 5


@dataclass
class EmitScheduleMessage(BaseMessage):
    """
    通知对端：在某个相对/绝对时刻发声（避免冲突）。
    """
    # 相对当前接收时刻的延迟（推荐，避免绝对时钟不同步）
    emit_after_ms: int = 10
    # 该 cycle 的声学段长度
    acoustic_window_ms: int = 25
    # 可选：绝对单调时刻，适配有统一时钟的链路
    next_emit_time_monotonic_s: float | None = None


@dataclass
class DetectionReportMessage(BaseMessage):
    """
    仅传“最小必要信息”以支持 BeepBeep / TwoWayToF 求解。
    """
    beacon_id: int = 0
    toa_sample_index: int | None = None
    toa_time_offset_s: float | None = None
    quality_score: float = 0.0
    accepted: bool = False
    sample_rate: int | None = None
    algorithm: str | None = None
    timestamp_monotonic_s: float | None = None

    # 可选：传前 K 个候选峰（用于 multipath/调试）
    candidates: List[Dict] = field(default_factory=list)
    quality_metrics: Dict | None = None
    tx_trigger_sample_index: int | None = None
    tx_trigger_time_s: float | None = None


@dataclass
class AckMessage(BaseMessage):
    ack_for: MsgType = "CYCLE_START"
    ok: bool = True
    reason: str = ""


@dataclass
class RangingResultMessage(BaseMessage):
    distance_m: float | None = None
    quality: float = 0.0
    algorithm: str = "beepbeep_like"
