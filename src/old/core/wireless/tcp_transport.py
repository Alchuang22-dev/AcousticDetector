# core/wireless/tcp_transport.py
from __future__ import annotations
from typing import Callable, Optional

from core.protocol.messages import BaseMessage
from core.protocol.codec import MessageCodec
from .transport_base import WirelessTransport


class TcpTransport:
    """
    电脑环境下的参考实现：用 TCP 模拟 Wi-Fi/BLE 数据通道。
    """

    def __init__(
        self,
        is_server: bool,
        host: str,
        port: int,
        codec: MessageCodec,
    ):
        self.is_server = is_server
        self.host = host
        self.port = port
        self.codec = codec
        self._on_message: Optional[Callable[[BaseMessage], None]] = None
        self._on_status: Optional[Callable[[str, dict], None]] = None

        self._sock = None
        self._conn = None
        self._running = False

    def start(self) -> None:
        import socket
        import threading

        self._running = True
        if self.is_server:
            srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            srv.bind((self.host, self.port))
            srv.listen(1)
            self._sock = srv

            def accept_loop():
                conn, _ = srv.accept()
                self._conn = conn
                if self._on_status:
                    self._on_status("connected", {})
                while self._running:
                    data = conn.recv(8192)
                    if not data:
                        break
                    if self._on_message:
                        msg = self.codec.decode(data)
                        self._on_message(msg)
                conn.close()
                if self._on_status:
                    self._on_status("disconnected", {})

            threading.Thread(target=accept_loop, daemon=True).start()
        else:
            cli = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            cli.connect((self.host, self.port))
            self._sock = cli
            self._conn = cli
            if self._on_status:
                self._on_status("connected", {})

    def stop(self) -> None:
        self._running = False
        if self._conn:
            try:
                self._conn.close()
            except Exception:
                pass
        if self._sock and self._sock is not self._conn:
            try:
                self._sock.close()
            except Exception:
                pass
        self._sock = None
        self._conn = None
        if self._on_status:
            self._on_status("disconnected", {})

    def connect(self, peer_id: str | None = None) -> None:
        # TCP client uses start() to connect; server ignores this call.
        if not self.is_server and not self.is_connected():
            self.start()

    def send(self, msg: BaseMessage) -> None:
        sock = self._conn if self._conn else self._sock
        if not sock:
            raise RuntimeError("Transport not started")
        payload = self.codec.encode(msg)
        sock.sendall(payload)

    def set_on_message(self, cb: Callable[[BaseMessage], None]) -> None:
        self._on_message = cb

    def set_on_status(self, cb: Callable[[str, dict], None]) -> None:
        self._on_status = cb

    def is_connected(self) -> bool:
        return self._conn is not None
