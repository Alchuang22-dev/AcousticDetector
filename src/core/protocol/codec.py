# core/protocol/codec.py
from __future__ import annotations
from typing import Protocol

from .messages import BaseMessage


class MessageCodec(Protocol):
    """
    负责编码/解码消息（JSON / msgpack / protobuf）。
    """

    def encode(self, msg: BaseMessage) -> bytes:
        ...

    def decode(self, payload: bytes) -> BaseMessage:
        ...


class JsonCodec:
    def encode(self, msg: BaseMessage) -> bytes:
        import json
        return json.dumps(msg, default=lambda o: o.__dict__).encode("utf-8")

    def decode(self, payload: bytes) -> BaseMessage:
        import json
        data = json.loads(payload.decode("utf-8"))
        msg_type = data.get("msg_type")
        from . import messages as m
        cls_map = {
            "HELLO": m.HelloMessage,
            "CONFIG_SYNC": m.ConfigSyncMessage,
            "CYCLE_START": m.CycleStartMessage,
            "EMIT_SCHEDULE": m.EmitScheduleMessage,
            "DETECTION_REPORT": m.DetectionReportMessage,
            "RANGING_RESULT": m.RangingResultMessage,
            "ACK": m.AckMessage,
        }
        cls = cls_map.get(msg_type, m.BaseMessage)
        return cls(**data)
