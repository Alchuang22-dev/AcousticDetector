# anchor_app.py
import threading
import queue
import time
import tkinter as tk
from tkinter import ttk, messagebox
import numpy as np
import sounddevice as sd
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure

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
from core.processing import analyze_round


class AnchorApp:
    def __init__(self) -> None:
        self.local_ip = get_local_ip()
        print("=" * 50)
        print(f"  Anchor IP: {self.local_ip}")
        print(f"  Listen Port: {net_cfg.anchor_listen_port}")
        print("=" * 50)
        print()
        
        self.waveform_data = np.zeros(int(audio_cfg.sample_rate * audio_cfg.round_duration))
        
        net_cfg.anchor_ip = self.local_ip
        
        self.root = tk.Tk()
        self.root.title("Anchor - Acoustic Ranging")
        self.status_var = tk.StringVar(value="Enter Target IP and click Connect")
        self.distance_var = tk.StringVar(value="-- m")
        self.fps_var = tk.StringVar(value="FPS: --")
        self.target_ip_var = tk.StringVar(value="")
        
        self.input_device_var = tk.StringVar()
        self.output_device_var = tk.StringVar()
        self.device_map_in = {}
        self.device_map_out = {}
        
        self._build_ui()
        self._refresh_audio_devices()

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

        self.endpoint: UDPJsonEndpoint | None = None

        self.loop_thread: threading.Thread | None = None
        self.running = threading.Event()
        self.round_counter = 0
        self.pending_results: dict[int, RoundFuture] = {}
        self.ui_queue: queue.Queue[tuple[str, str]] = queue.Queue()
        self.root.after(100, self._drain_ui_queue)
        
        self._setup_waveform_plot()

    def _build_ui(self) -> None:
        main = ttk.Frame(self.root, padding=16)
        main.pack(fill="both", expand=True)
        
        # Local IP display
        local_frame = ttk.Frame(main)
        local_frame.pack(fill="x", pady=(0, 8))
        ttk.Label(local_frame, text="Local IP:", font=("Arial", 10)).pack(side="left")
        ttk.Label(
            local_frame, 
            text=f"{self.local_ip}:{net_cfg.anchor_listen_port}", 
            font=("Consolas", 12, "bold"),
            foreground="blue"
        ).pack(side="left", padx=8)
        
        # --- Audio Device Selection UI ---
        audio_frame = ttk.LabelFrame(main, text="Audio Settings", padding=8)
        audio_frame.pack(fill="x", pady=(0, 12))
        
        ttk.Label(audio_frame, text="Input (Mic):").grid(row=0, column=0, sticky="w")
        self.combo_in = ttk.Combobox(audio_frame, textvariable=self.input_device_var, state="readonly", width=40)
        self.combo_in.grid(row=0, column=1, padx=5, sticky="ew")
        self.combo_in.bind("<<ComboboxSelected>>", self._on_device_changed)

        ttk.Label(audio_frame, text="Output (Spk):").grid(row=1, column=0, sticky="w")
        self.combo_out = ttk.Combobox(audio_frame, textvariable=self.output_device_var, state="readonly", width=40)
        self.combo_out.grid(row=1, column=1, padx=5, sticky="ew")
        self.combo_out.bind("<<ComboboxSelected>>", self._on_device_changed)
        
        ttk.Button(audio_frame, text="Refresh", command=self._refresh_audio_devices).grid(row=0, column=2, rowspan=2, padx=5)
        # ---------------------------------
        
        # Target IP input
        ip_frame = ttk.Frame(main)
        ip_frame.pack(fill="x", pady=(0, 12))
        ttk.Label(ip_frame, text="Target IP:").pack(side="left")
        self.ip_entry = ttk.Entry(ip_frame, textvariable=self.target_ip_var, width=16)
        self.ip_entry.pack(side="left", padx=4)
        self.connect_btn = ttk.Button(ip_frame, text="Connect", command=self._connect)
        self.connect_btn.pack(side="left", padx=4)
        
        ttk.Label(main, text="Distance (m)", font=("Arial", 16)).pack()
        ttk.Label(
            main, textvariable=self.distance_var, font=("Arial", 28, "bold")
        ).pack(pady=8)

        ttk.Label(main, textvariable=self.status_var, font=("Arial", 12)).pack(pady=4)
        ttk.Label(main, textvariable=self.fps_var, font=("Arial", 12)).pack(pady=4)

        self.waveform_frame = ttk.Frame(main)
        self.waveform_frame.pack(fill="both", expand=True, pady=10)
        self._setup_waveform_plot()

        btn_frame = ttk.Frame(main)
        btn_frame.pack(pady=12)
        self.start_btn = ttk.Button(btn_frame, text="Start Ranging", command=self.start, state="disabled")
        self.start_btn.grid(row=0, column=0, padx=8)
        ttk.Button(btn_frame, text="Stop Ranging", command=self.stop).grid(row=0, column=1, padx=8)
        
    def _refresh_audio_devices(self) -> None:
        try:
            devices = sd.query_devices()
            host_api_idx = sd.default.hostapi
            
            in_list = []
            out_list = []
            self.device_map_in = {}
            self.device_map_out = {}

            default_in = sd.default.device[0]
            default_out = sd.default.device[1]
            
            sel_in = ""
            sel_out = ""

            for idx, dev in enumerate(devices):
                name = dev['name']
                if dev['hostapi'] != host_api_idx:
                    continue
                    
                label = f"{idx}: {name}"
                
                if dev['max_input_channels'] > 0:
                    in_list.append(label)
                    self.device_map_in[label] = idx
                    if idx == default_in:
                        sel_in = label
                
                if dev['max_output_channels'] > 0:
                    out_list.append(label)
                    self.device_map_out[label] = idx
                    if idx == default_out:
                        sel_out = label

            self.combo_in['values'] = in_list
            self.combo_out['values'] = out_list
            
            if sel_in and not self.input_device_var.get():
                self.combo_in.set(sel_in)
            if sel_out and not self.output_device_var.get():
                self.combo_out.set(sel_out)
                
            self._on_device_changed()
            
        except Exception as e:
            messagebox.showerror("Audio Error", f"Failed to query devices: {e}")

    def _on_device_changed(self, event=None) -> None:
        in_label = self.input_device_var.get()
        out_label = self.output_device_var.get()
        
        in_idx = self.device_map_in.get(in_label)
        out_idx = self.device_map_out.get(out_label)
        
        if in_idx is not None and out_idx is not None:
            audio_cfg.device = (in_idx, out_idx)
            print(f"[Anchor] Audio device updated: Input={in_idx}, Output={out_idx}")
        else:
            print("[Anchor] Waiting for valid device selection...")

    def _setup_waveform_plot(self):
        if hasattr(self, 'canvas'):
            self.canvas.get_tk_widget().pack_forget()
        self.fig = Figure(figsize=(6, 2), dpi=100)
        self.ax = self.fig.add_subplot(111)
        self.line, = self.ax.plot([], [], lw=0.8)
        self.ax.set_xlim(0, len(self.waveform_data))
        self.ax.set_ylim(-1, 1)
        self.ax.set_title("Received Waveform")
        self.ax.set_xlabel("Sample Index")
        self.ax.set_ylabel("Amplitude")
        self.canvas = FigureCanvasTkAgg(self.fig, master=self.waveform_frame)
        self.canvas.draw()
        self.canvas.get_tk_widget().pack(fill="both", expand=True)

    def _update_waveform(self, data: np.ndarray):
        self.waveform_data = data
        x = np.arange(len(data))
        self.line.set_data(x, data)
        self.ax.set_xlim(0, len(data))
        self.ax.set_ylim(np.min(data), np.max(data))
        self.canvas.draw()

    def _connect(self) -> None:
        target_ip = self.target_ip_var.get().strip()
        if not target_ip:
            messagebox.showwarning("Warning", "Please enter Target IP address")
            return

        # Validate IP format
        try:
            parts = target_ip.split(".")
            if len(parts) != 4 or not all(0 <= int(p) <= 255 for p in parts):
                raise ValueError()
        except ValueError:
            messagebox.showerror("Error", "Invalid IP address format")
            return

        # Close existing endpoint if any
        if self.endpoint:
            self.endpoint.close()

        net_cfg.target_ip = target_ip
        self.endpoint = UDPJsonEndpoint(
            local_port=net_cfg.anchor_listen_port,
            peer_ip=target_ip,
            peer_port=net_cfg.target_listen_port,
        )
        self.endpoint.add_handler(self._handle_packet)

        self.ip_entry.config(state="disabled")
        self.connect_btn.config(state="disabled")
        self.start_btn.config(state="normal")
        self.status_var.set(f"Connected to {target_ip}, click Start Ranging")
        print(f"[Anchor] Connected to Target: {target_ip}:{net_cfg.target_listen_port}")

    def start(self) -> None:
        if not self.endpoint:
            messagebox.showwarning("Warning", "Please connect to Target first")
            return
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
        print("[Anchor] Measurement loop started")
        last_time = time.perf_counter()
        while self.running.is_set():
            self.round_counter += 1
            round_id = self.round_counter
            print(f"[Anchor] Starting round {round_id}")
            
            future = RoundFuture()
            self.pending_results[round_id] = future
            self.endpoint.send({"type": "round_start", "round": round_id})
            time.sleep(net_cfg.start_guard)
            
            try:
                print(f"[Anchor] Running engine for round {round_id}")
                playback = self.engine.signal_bank.build_playback_wave(ROLE_ANCHOR, audio_cfg)
                recording = self.engine.front_end.play_and_record(playback)
                self.root.after(0, self._update_waveform, recording.copy())
                anchor_result = analyze_round(
                    ROLE_ANCHOR,
                    recording,
                    self.engine.templates,
                    audio_cfg,
                    proc_cfg,
                )
                print(f"[Anchor] Engine done, delta={anchor_result.delta}")
            except Exception as exc:
                print(f"[Anchor] Audio error: {exc}")
                self.ui_queue.put(("status", f"Audio error: {exc}"))
                self.running.clear()
                break

            print(f"[Anchor] Waiting for target response...")
            target_payload = future.wait(timeout=net_cfg.round_timeout)
            
            now = time.perf_counter()
            fps = 1.0 / (now - last_time)
            last_time = now
            self.ui_queue.put(("fps", f"FPS: {fps:.2f}"))
            print(f"[Anchor] FPS: {fps:.2f}")
            
            if not target_payload:
                print(f"[Anchor] Timeout waiting for target!")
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
            print(f"[Anchor] Round {round_id} done, distance={distance:.3f}m")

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