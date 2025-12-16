# core/messaging.py
from __future__ import annotations

from dataclasses import asdict
from typing import Callable, Optional

from .models import RangingResult
from core.protocol.messages import CycleStartMessage, EmitScheduleMessage


class MessagingClient:
    """
    Anchor <-> Target 通信抽象。
    初版可以用 TCP/UDP 实现，这里只定义接口。
    """

    def __init__(self, is_server: bool, host: str = "127.0.0.1", port: int = 50000):
        self.is_server = is_server
        self.host = host
        self.port = port
        self.sock = None
        self.on_message: Optional[Callable[[dict], None]] = None
        self._running = False
        self._conn = None
        self.on_disconnect: Optional[Callable[[], None]] = None

    def start(self) -> None:
        """启动通信（监听或连接）。"""
        import socket
        import threading

        self._running = True
        if self.is_server:
            srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            srv.bind((self.host, self.port))
            srv.listen(1)
            self.sock = srv
            print(f"[Messaging] server listening on {self.host}:{self.port}")

            def accept_loop():
                while self._running:
                    try:
                        conn, _ = srv.accept()
                    except OSError:
                        break
                    self._conn = conn
                    self._receive_from_socket(conn)

            threading.Thread(target=accept_loop, daemon=True).start()
        else:
            cli = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            try:
                cli.connect((self.host, self.port))
            except OSError:
                # 目标未监听时保持未连接状态
                print(f"[Messaging] client connect failed to {self.host}:{self.port}")
                return
            self.sock = cli
            self._conn = cli
            print(f"[Messaging] client connected to {self.host}:{self.port}")
            threading.Thread(target=self._receive_from_socket, args=(cli,), daemon=True).start()

    def send_json(self, data: dict) -> None:
        """发送一条 JSON 消息。"""
        import json
        if not self.sock and not self._conn:
            print("[Messaging] send_json skipped: no connection")
            return
        msg_type = data.get("type", "unknown")
        print(f"[Messaging] send_json type={msg_type} target={self.host}:{self.port}")
        payload = json.dumps(data).encode("utf-8") + b"\n"
        target = self._conn if self._conn is not None else self.sock
        if target is None:
            print("[Messaging] send_json skipped: target is None")
            return
        try:
            target.sendall(payload)
        except OSError:
            # 未连接或连接断开时丢弃
            print("[Messaging] send_json failed: OSError sendall")
            return

    def send_ranging_result(self, result: RangingResult) -> None:
        """发送测距结果的帮助方法。"""
        data = {"type": "ranging_result", "payload": asdict(result)}
        self.send_json(data)

    def send_detection_report(self, report: dict) -> None:
        """发送 detection report（用于 BeepBeep/双端融合）。"""
        data = {"type": "detection_report", "payload": report}
        self.send_json(data)

    def send_cycle_messages(self, start: CycleStartMessage, sched: EmitScheduleMessage) -> None:
        self.send_json(asdict(start))
        self.send_json(asdict(sched))

    def is_connected(self) -> bool:
        return self._conn is not None

    def stop(self) -> None:
        self._running = False
        try:
            if self._conn:
                self._conn.close()
        except Exception:
            pass
        try:
            if self.sock:
                self.sock.close()
        except Exception:
            pass
        self._conn = None
        self.sock = None
        print("[Messaging] stopped and connection cleared")

    def _handle_disconnect(self):
        self._conn = None
        if self.on_disconnect:
            try:
                self.on_disconnect()
            except Exception:
                pass

    def receive_loop(self) -> None:
        """
        阻塞读取循环，可在单独线程中调用。
        收到消息时触发 self.on_message 回调。
        """
        if self.is_server and self._conn is None:
            return
        sock = self._conn if self._conn is not None else self.sock
        if sock is None:
            return
        self._receive_from_socket(sock)

    # === 内部辅助 === #
    def _receive_from_socket(self, sock) -> None:
        import json
        buffer = b""
        while self._running:
            try:
                chunk = sock.recv(4096)
            except OSError:
                print("[Messaging] recv failed, closing connection")
                break
            if not chunk:
                break
            buffer += chunk
            while b"\n" in buffer:
                line, buffer = buffer.split(b"\n", 1)
                if not line:
                    continue
                try:
                    data = json.loads(line.decode("utf-8"))
                    print(f"[Messaging] recv type={data.get('type')}")
                    if self.on_message:
                        self.on_message(data)
                except json.JSONDecodeError:
                    continue
        self._handle_disconnect()
