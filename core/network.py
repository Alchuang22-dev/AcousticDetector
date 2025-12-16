# core/network.py
from __future__ import annotations
import json
import socket
import threading
from typing import Callable, Any


class UDPJsonEndpoint:
    def __init__(self, local_port: int, peer_ip: str, peer_port: int) -> None:
        self.peer = (peer_ip, peer_port)
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(("", local_port))
        self.handlers: list[Callable[[dict[str, Any]], None]] = []
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._listen, daemon=True)
        self._thread.start()

    def _listen(self) -> None:
        while not self._stop.is_set():
            try:
                data, _ = self.sock.recvfrom(65535)
            except OSError:
                break
            try:
                payload = json.loads(data.decode("utf-8"))
            except json.JSONDecodeError:
                continue
            for handler in list(self.handlers):
                handler(payload)

    def send(self, payload: dict[str, Any]) -> None:
        self.sock.sendto(json.dumps(payload).encode("utf-8"), self.peer)

    def add_handler(self, handler: Callable[[dict[str, Any]], None]) -> None:
        self.handlers.append(handler)

    def close(self) -> None:
        self._stop.set()
        try:
            self.sock.close()
        except OSError:
            pass