# core/wireless/transport_base.py
from __future__ import annotations
from typing import Callable, Optional, Protocol, Literal

from core.protocol.messages import BaseMessage
from core.protocol.codec import MessageCodec


class WirelessTransport(Protocol):
    """
    传输层抽象：TCP/UDP/BLE/Wi-Fi Direct 都要实现这个接口。
    """

    def start(self) -> None:
        ...

    def stop(self) -> None:
        ...

    def connect(self, peer_id: str | None = None) -> None:
        """
        可选：主动连接/配对（BLE/GATT、TCP client 等）。
        """
        ...

    def send(self, msg: BaseMessage) -> None:
        ...

    def set_on_message(self, cb: Callable[[BaseMessage], None]) -> None:
        ...

    def set_on_status(self, cb: Callable[[Literal["connected", "disconnected", "error"], dict], None]) -> None:
        """
        可选：状态回调，便于 BLE/无线实现连接管理。
        """
        ...

    def is_connected(self) -> bool:
        """
        可选：查询是否已建立数据通道（BLE 链路/TCP 会话）。
        """
        ...
