from __future__ import annotations
import socket
import threading
from typing import Callable, Optional

from core.protocol.messages import BaseMessage
from core.protocol.codec import MessageCodec


class UdpTransport:
    """
    轻量级 UDP 传输，适合局域网/仿真。仅提供最小可靠性（乱序需上层处理）。
    """

    def __init__(self, host: str, port: int, peer_host: str, peer_port: int, codec: MessageCodec):
        self.host = host
        self.port = port
        self.peer = (peer_host, peer_port)
        self.codec = codec
        self._sock: Optional[socket.socket] = None
        self._on_message: Optional[Callable[[BaseMessage], None]] = None
        self._on_status: Optional[Callable[[str, dict], None]] = None
        self._running = False

    def start(self) -> None:
        self._sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self._sock.bind((self.host, self.port))
        self._running = True
        if self._on_status:
            self._on_status("connected", {})

        def loop():
            while self._running:
                try:
                    data, _ = self._sock.recvfrom(8192)
                except OSError:
                    break
                if not data:
                    continue
                if self._on_message:
                    msg = self.codec.decode(data)
                    self._on_message(msg)

        threading.Thread(target=loop, daemon=True).start()

    def stop(self) -> None:
        self._running = False
        if self._sock:
            try:
                self._sock.close()
            except Exception:
                pass
        self._sock = None
        if self._on_status:
            self._on_status("disconnected", {})

    def connect(self, peer_id: str | None = None) -> None:
        # UDP is connectionless; nothing to do.
        return

    def send(self, msg: BaseMessage) -> None:
        if not self._sock:
            raise RuntimeError("Transport not started")
        payload = self.codec.encode(msg)
        self._sock.sendto(payload, self.peer)

    def set_on_message(self, cb: Callable[[BaseMessage], None]) -> None:
        self._on_message = cb

    def set_on_status(self, cb: Callable[[str, dict], None]) -> None:
        self._on_status = cb

    def is_connected(self) -> bool:
        return self._running and self._sock is not None
