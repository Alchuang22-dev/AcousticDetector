# core/wireless/ble_transport.py
from __future__ import annotations
from typing import Callable, Optional

from core.protocol.messages import BaseMessage
from core.protocol.codec import MessageCodec


class BleTransport:
    """
    BLE 传输占位实现：桌面环境用本地 loopback；真机可替换为 GATT/Notification。
    """

    def __init__(self, codec: MessageCodec):
        self.codec = codec
        self._on_message: Optional[Callable[[BaseMessage], None]] = None
        self._on_status: Optional[Callable[[str, dict], None]] = None
        self._running = False
        self._connected = False

    def start(self) -> None:
        self._running = True
        self._connected = True
        if self._on_status:
            self._on_status("connected", {})

    def stop(self) -> None:
        self._running = False
        self._connected = False
        if self._on_status:
            self._on_status("disconnected", {})

    def connect(self, peer_id: str | None = None) -> None:
        # Desktop placeholder does not need explicit connect
        if not self._running:
            self.start()

    def send(self, msg: BaseMessage) -> None:
        # In desktop placeholder, directly loopback to on_message for local testing
        if not self._running:
            raise RuntimeError("BLE transport not started")
        if self._on_message:
            decoded = self.codec.decode(self.codec.encode(msg))
            self._on_message(decoded)

    def set_on_message(self, cb: Callable[[BaseMessage], None]) -> None:
        self._on_message = cb

    def set_on_status(self, cb: Callable[[str, dict], None]) -> None:
        self._on_status = cb

    def is_connected(self) -> bool:
        return self._running and self._connected
