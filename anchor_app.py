# anchor_app.py
import threading
import queue
import time
import tkinter as tk
from tkinter import ttk, messagebox

from core.config import (
    ROLE_ANCHOR,
    audio as audio_cfg,
    processing as proc_cfg,
    calibration as calib_cfg,
    network as net_cfg,
    logging as log_cfg,
)
from core.signal_design import build_signal_bank
from core.measurement import MeasurementEngine, DistanceSolver
from core.network import UDPJsonEndpoint
from core.data_logger import MeasurementLogger
from core.utils import RoundFuture, get_local_ip


class AnchorApp:
    def __init__(self) -> None:
        self.local_ip = get_local_ip()
        print("=" * 50)
        print(f"  Anchor IP: {self.local_ip}")
        print(f"  Listen Port: {net_cfg.anchor_listen_port}")
        print("=" * 50)
        print()
        
        net_cfg.anchor_ip = self.local_ip
        
        self.root = tk.Tk()
        self.root.title("Anchor - Acoustic Ranging")
        self.status_var = tk.StringVar(value="Idle")
        self.distance_var = tk.StringVar(value="-- m")
        self.fps_var = tk.StringVar(value="FPS: --")
        self._build_ui()

        self.logger = MeasurementLogger(log_cfg)
        signals = build_signal_bank(audio_cfg, proc_cfg)
        self.engine = MeasurementEngine(
            role=ROLE_ANCHOR,
            audio_cfg=audio_cfg,
            proc_cfg=proc_cfg,
            calib_cfg=calib_cfg,
            signal_bank=signals,
            logger=self.logger,
        )
        self.solver = DistanceSolver(calib_cfg, logger=self.logger)

        self.endpoint = UDPJsonEndpoint(
            local_port=net_cfg.anchor_listen_port,
            peer_ip=net_cfg.target_ip,
            peer_port=net_cfg.target_listen_port,
        )
        self.endpoint.add_handler(self._handle_packet)

        self.loop_thread: threading.Thread | None = None
        self.running = threading.Event()
        self.round_counter = 0
        self.pending_results: dict[int, RoundFuture] = {}
        self.ui_queue: queue.Queue[tuple[str, str]] = queue.Queue()
        self.root.after(100, self._drain_ui_queue)

    def _build_ui(self) -> None:
        main = ttk.Frame(self.root, padding=16)
        main.pack(fill="both", expand=True)
        
        ip_frame = ttk.Frame(main)
        ip_frame.pack(fill="x", pady=(0, 12))
        ttk.Label(ip_frame, text="Local IP:", font=("Arial", 10)).pack(side="left")
        ttk.Label(
            ip_frame, 
            text=f"{self.local_ip}:{net_cfg.anchor_listen_port}", 
            font=("Consolas", 12, "bold"),
            foreground="blue"
        ).pack(side="left", padx=8)
        
        ttk.Label(main, text="Distance (m)", font=("Arial", 16)).pack()
        ttk.Label(
            main, textvariable=self.distance_var, font=("Arial", 28, "bold")
        ).pack(pady=8)

        ttk.Label(main, textvariable=self.status_var, font=("Arial", 12)).pack(pady=4)
        ttk.Label(main, textvariable=self.fps_var, font=("Arial", 12)).pack(pady=4)

        btn_frame = ttk.Frame(main)
        btn_frame.pack(pady=12)
        ttk.Button(btn_frame, text="Start Ranging", command=self.start).grid(row=0, column=0, padx=8)
        ttk.Button(btn_frame, text="Stop Ranging", command=self.stop).grid(row=0, column=1, padx=8)

    def start(self) -> None:
        if self.running.is_set():
            return
        self.running.set()
        self.loop_thread = threading.Thread(target=self._measurement_loop, daemon=True)
        self.loop_thread.start()
        self.status_var.set("Ranging...")

    def stop(self) -> None:
        self.running.clear()
        self.status_var.set("Stopped")

    def _measurement_loop(self) -> None:
        last_time = time.perf_counter()
        while self.running.is_set():
            self.round_counter += 1
            round_id = self.round_counter
            future = RoundFuture()
            self.pending_results[round_id] = future
            self.endpoint.send({"type": "round_start", "round": round_id})
            time.sleep(net_cfg.start_guard)
            try:
                anchor_result = self.engine.run_round(round_id)
            except Exception as exc:
                self.ui_queue.put(("status", f"Audio error: {exc}"))
                self.running.clear()
                break

            target_payload = future.wait(timeout=net_cfg.round_timeout)
            if not target_payload:
                self.ui_queue.put(("status", f"Timeout waiting for target (round {round_id})"))
                continue

            anchor_delta = anchor_result.delta
            target_delta = target_payload["delta"]

            target_result = anchor_result.__class__(
                role="target",
                t_self=target_payload["t_self"],
                t_remote=target_payload["t_remote"],
                delta=target_delta,
                snr_self=target_payload["snr_self"],
                snr_remote=target_payload["snr_remote"],
            )

            distance = self.solver.solve(round_id, anchor_result, target_result)
            self.ui_queue.put(("distance", f"{distance:.3f} m"))
            self.ui_queue.put(("status", f"Round {round_id} done"))
            now = time.perf_counter()
            fps = 1.0 / (now - last_time)
            last_time = now
            self.ui_queue.put(("fps", f"FPS: {fps:.2f}"))

        self.status_var.set("Idle")

    def _handle_packet(self, payload: dict) -> None:
        if payload.get("type") != "round_result":
            return
        round_id = payload.get("round")
        future = self.pending_results.get(round_id)
        if future:
            future.set(payload)

    def _drain_ui_queue(self) -> None:
        while not self.ui_queue.empty():
            key, value = self.ui_queue.get()
            if key == "distance":
                self.distance_var.set(value)
            elif key == "status":
                self.status_var.set(value)
            elif key == "fps":
                self.fps_var.set(value)
        self.root.after(80, self._drain_ui_queue)

    def run(self) -> None:
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.mainloop()

    def _on_close(self) -> None:
        self.stop()
        if self.endpoint:
            self.endpoint.close()
        self.logger.close()
        self.root.destroy()


if __name__ == "__main__":
    app = AnchorApp()
    app.run()