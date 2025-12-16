# core/utils.py
import socket
import time
from threading import Event
from typing import Callable, Any


def get_local_ip() -> str:
    try:
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.settimeout(0.1)
        s.connect(("8.8.8.8", 80))
        ip = s.getsockname()[0]
        s.close()
        return ip
    except Exception:
        try:
            hostname = socket.gethostname()
            ip = socket.gethostbyname(hostname)
            if ip.startswith("127."):
                raise ValueError("Got loopback address")
            return ip
        except Exception:
            return "127.0.0.1"


def wait_until(timestamp: float) -> None:
    while True:
        now = time.perf_counter()
        delta = timestamp - now
        if delta <= 0:
            return
        time.sleep(min(delta, 0.005))


class RoundFuture:
    """简单的事件容器，用于等待对端结果"""

    def __init__(self) -> None:
        self._event = Event()
        self._payload: dict[str, Any] | None = None

    def set(self, payload: dict[str, Any]) -> None:
        self._payload = payload
        self._event.set()

    def wait(self, timeout: float | None = None) -> dict[str, Any] | None:
        ok = self._event.wait(timeout)
        return self._payload if ok else None