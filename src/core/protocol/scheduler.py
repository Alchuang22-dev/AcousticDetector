# core/protocol/scheduler.py
from __future__ import annotations
from dataclasses import dataclass
from typing import Literal, Optional

from core.protocol.messages import EmitScheduleMessage, CycleStartMessage


@dataclass
class CycleSchedule:
    cycle_id: int
    emit_after_ms: int
    acoustic_window_ms: int
    guard_time_ms: int
    deadline_ms: int


class CycleScheduler:
    """
    负责在 20 Hz 下生成可执行的“发声/录音计划”，并尽量避免冲突：
    - Anchor 主导：发 schedule
    - Target 跟随：按 schedule 行事
    """

    def __init__(self, role: Literal["anchor", "target"]):
        self.role = role
        self.current_cycle_id = 0

    def build_next_schedule(self, cycle_id: int) -> CycleSchedule:
        # 20 Hz => 50 ms per cycle. Anchor主导，Target按计划延迟发射。
        base_deadline = 50
        guard = 5
        emit_after = 10 if self.role == "anchor" else 20
        acoustic_window = 25
        return CycleSchedule(
            cycle_id=cycle_id,
            emit_after_ms=emit_after,
            acoustic_window_ms=acoustic_window,
            guard_time_ms=guard,
            deadline_ms=base_deadline,
        )

    def to_messages(self, session_id: str, cycle_id: int, sender_role: str) -> tuple[CycleStartMessage, EmitScheduleMessage]:
        sched = self.build_next_schedule(cycle_id)
        start_msg = CycleStartMessage(
            msg_type="CYCLE_START",
            session_id=session_id,
            cycle_id=cycle_id,
            sender_role=sender_role,
            deadline_ms=sched.deadline_ms,
            guard_time_ms=sched.guard_time_ms,
        )
        emit_msg = EmitScheduleMessage(
            msg_type="EMIT_SCHEDULE",
            session_id=session_id,
            cycle_id=cycle_id,
            sender_role=sender_role,
            emit_after_ms=sched.emit_after_ms,
            acoustic_window_ms=sched.acoustic_window_ms,
        )
        return start_msg, emit_msg

    def next_cycle_id(self) -> int:
        self.current_cycle_id += 1
        return self.current_cycle_id

    def reset(self) -> None:
        self.current_cycle_id = 0
