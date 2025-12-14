# core/protocol/session_state.py
from __future__ import annotations
from dataclasses import dataclass, field
from typing import Dict, Literal, Optional

from core.protocol.messages import BaseMessage, DetectionReportMessage


@dataclass
class CycleState:
    cycle_id: int
    status: Literal[
        "INIT",
        "SCHEDULED",
        "ACOUSTIC_RUNNING",
        "DETECTION_DONE",
        "REMOTE_DETECTION_RCVD",
        "RANGING_DONE",
        "FAILED",
    ] = "INIT"
    deadline_monotonic: float | None = None

    local_detection: DetectionReportMessage | None = None
    remote_detection: DetectionReportMessage | None = None
    meta: Dict = field(default_factory=dict)


@dataclass
class SessionState:
    session_id: str
    role: Literal["anchor", "target"]
    current_cycle_id: int = 0
    cycles: Dict[int, CycleState] = field(default_factory=dict)

    def get_or_create_cycle(self, cycle_id: int) -> CycleState:
        if cycle_id not in self.cycles:
            self.cycles[cycle_id] = CycleState(cycle_id=cycle_id)
        if cycle_id > self.current_cycle_id:
            self.current_cycle_id = cycle_id
        return self.cycles[cycle_id]

    def prune_old_cycles(self, keep_last: int = 5) -> None:
        threshold = self.current_cycle_id - keep_last
        for cid in list(self.cycles.keys()):
            if cid < threshold:
                self.cycles.pop(cid, None)

    def mark_failed_if_overdue(self, now: float) -> None:
        for cs in self.cycles.values():
            if cs.deadline_monotonic is not None and now > cs.deadline_monotonic and cs.status != "RANGING_DONE":
                cs.status = "FAILED"
