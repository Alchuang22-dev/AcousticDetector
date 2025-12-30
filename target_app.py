# target_app.py
import threading
import tkinter as tk
from tkinter import ttk, messagebox

import numpy as np
import sounddevice as sd
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure

from core.config import (
    ROLE_TARGET,
    audio as audio_cfg,
    processing as proc_cfg,
    calibration as calib_cfg,
    network as net_cfg,
    logging as log_cfg,
)
from core.signal_design import build_signal_bank
from core.measurement import MeasurementEngine
from core.network import UDPJsonEndpoint
from core.data_logger import MeasurementLogger
from core.utils import get_local_ip
from core.processing import analyze_round


class TargetApp:
    def __init__(self) -> None:
        self.local_ip = get_local_ip()
        print("=" * 50)
        print(f"  Target IP: {self.local_ip}")
        print(f"  Listen Port: {net_cfg.target_listen_port}")
        print("=" * 50)
        print()
        
        self.waveform_data = np.zeros(int(audio_cfg.sample_rate * audio_cfg.round_duration))

        self.root = tk.Tk()
        self.root.title("Target - Acoustic Ranging")
        self.status_var = tk.StringVar(value="Enter Anchor IP and click Connect")
        self.last_delta = tk.StringVar(value="delta = --")
        self.anchor_ip_var = tk.StringVar(value="")
        
        self.input_device_var = tk.StringVar()
        self.output_device_var = tk.StringVar()
        self.device_map_in = {}
        self.device_map_out = {}
        
        self._build_ui()
        self._refresh_audio_devices()

        self.logger = MeasurementLogger(log_cfg)
        signals = build_signal_bank(audio_cfg, proc_cfg)
        self.engine = MeasurementEngine(
            role=ROLE_TARGET,
            audio_cfg=audio_cfg,
            proc_cfg=proc_cfg,
            calib_cfg=calib_cfg,
            signal_bank=signals,
            logger=self.logger,
        )

        self.endpoint: UDPJsonEndpoint | None = None
        self.ready = threading.Event()
        
        self._setup_waveform_plot()

    def _build_ui(self) -> None:
        frame = ttk.Frame(self.root, padding=16)
        frame.pack(fill="both", expand=True)
        ttk.Label(frame, text="Target Node", font=("Arial", 18, "bold")).pack()

        # Local IP display
        local_frame = ttk.Frame(frame)
        local_frame.pack(fill="x", pady=(8, 4))
        ttk.Label(local_frame, text="Local IP:", font=("Arial", 10)).pack(side="left")
        ttk.Label(
            local_frame,
            text=f"{self.local_ip}:{net_cfg.target_listen_port}",
            font=("Consolas", 12, "bold"),
            foreground="blue"
        ).pack(side="left", padx=8)

        # --- Audio Device Selection UI ---
        audio_frame = ttk.LabelFrame(frame, text="Audio Settings", padding=8)
        audio_frame.pack(fill="x", pady=8)
        
        ttk.Label(audio_frame, text="Input (Mic):").grid(row=0, column=0, sticky="w")
        self.combo_in = ttk.Combobox(audio_frame, textvariable=self.input_device_var, state="readonly", width=40)
        self.combo_in.grid(row=0, column=1, padx=5, sticky="ew")
        self.combo_in.bind("<<ComboboxSelected>>", self._on_device_changed)

        ttk.Label(audio_frame, text="Output (Spk):").grid(row=1, column=0, sticky="w")
        self.combo_out = ttk.Combobox(audio_frame, textvariable=self.output_device_var, state="readonly", width=40)
        self.combo_out.grid(row=1, column=1, padx=5, sticky="ew")
        self.combo_out.bind("<<ComboboxSelected>>", self._on_device_changed)
        
        ttk.Button(audio_frame, text="Refresh", command=self._refresh_audio_devices).grid(row=0, column=2, rowspan=2, padx=5)

        # Anchor IP input
        ip_frame = ttk.Frame(frame)
        ip_frame.pack(fill="x", pady=8)
        ttk.Label(ip_frame, text="Anchor IP:").pack(side="left")
        self.ip_entry = ttk.Entry(ip_frame, textvariable=self.anchor_ip_var, width=16)
        self.ip_entry.pack(side="left", padx=4)
        self.connect_btn = ttk.Button(ip_frame, text="Connect", command=self._connect)
        self.connect_btn.pack(side="left", padx=4)

        ttk.Label(frame, textvariable=self.status_var).pack(pady=8)
        ttk.Label(frame, textvariable=self.last_delta, font=("Consolas", 14)).pack(pady=4)

        self.waveform_frame = ttk.Frame(frame)
        self.waveform_frame.pack(fill="both", expand=True, pady=10)
        self._setup_waveform_plot()

        btn_frame = ttk.Frame(frame)
        btn_frame.pack(pady=8)
        self.start_btn = ttk.Button(btn_frame, text="Start Listening", command=self.start, state="disabled")
        self.start_btn.pack(side="left", padx=8)
        ttk.Button(btn_frame, text="Stop", command=self.stop).pack(side="left", padx=8)
        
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
                # Filter by hostapi if needed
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
            print(f"[Target] Audio device updated: Input={in_idx}, Output={out_idx}")
        else:
            print("[Target] Waiting for valid device selection...")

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
        anchor_ip = self.anchor_ip_var.get().strip()
        if not anchor_ip:
            messagebox.showwarning("Warning", "Please enter Anchor IP address")
            return

        # Validate IP format
        try:
            parts = anchor_ip.split(".")
            if len(parts) != 4 or not all(0 <= int(p) <= 255 for p in parts):
                raise ValueError()
        except ValueError:
            messagebox.showerror("Error", "Invalid IP address format")
            return

        # Close existing endpoint if any
        if self.endpoint:
            self.endpoint.close()

        net_cfg.anchor_ip = anchor_ip
        self.endpoint = UDPJsonEndpoint(
            local_port=net_cfg.target_listen_port,
            peer_ip=anchor_ip,
            peer_port=net_cfg.anchor_listen_port,
        )
        self.endpoint.add_handler(self._handle_packet)

        self.ip_entry.config(state="disabled")
        self.connect_btn.config(state="disabled")
        self.start_btn.config(state="normal")
        self.status_var.set(f"Connected to {anchor_ip}, click Start Listening")
        print(f"[Target] Connected to Anchor: {anchor_ip}:{net_cfg.anchor_listen_port}")

    def start(self) -> None:
        if not self.endpoint:
            messagebox.showwarning("Warning", "Please connect to Anchor first")
            return
        self.ready.set()
        self.status_var.set("Listening, auto-responding to round_start")
        print("[Target] Started listening for round_start")

    def stop(self) -> None:
        self.ready.clear()
        self.status_var.set("Stopped")
        print("[Target] Stopped listening")

    def _handle_packet(self, payload: dict) -> None:
        if payload.get("type") != "round_start":
            return
        if not self.ready.is_set():
            return
        round_id = payload.get("round", -1)
        print(f"[Target] Received round_start for round {round_id}")
        self.status_var.set(f"Running Round {round_id}")
        threading.Thread(
            target=self._run_round, args=(round_id,), daemon=True
        ).start()

    def _run_round(self, round_id: int) -> None:
        try:
            print(f"[Target] Running engine for round {round_id}")
            playback = self.engine.signal_bank.build_playback_wave(ROLE_TARGET, audio_cfg)
            recording = self.engine.front_end.play_and_record(playback)
            
            max_amp = np.max(np.abs(recording))
            print(f"[DEBUG] Max Amplitude: {max_amp:.6f}")
            if max_amp < 0.001:
                print("[ERROR] Recoring is close to silence! Check microphone accessibility or try again。")
            
            self.root.after(0, self._update_waveform, recording.copy())
            result = analyze_round(
                ROLE_TARGET,
                recording,
                self.engine.templates,
                audio_cfg,
                proc_cfg,
            )
            print(f"[Target] Engine done, delta={result.delta}")
        except Exception as exc:
            print(f"[Target] Audio error: {exc}")
            self.status_var.set(f"Audio error: {exc}")
            return

        self.last_delta.set(f"delta={result.delta:.6f}s SNR={result.snr_self:.1f}/{result.snr_remote:.1f}")
        self.status_var.set(f"Round {round_id} done, waiting for next")
        self.endpoint.send(
            {
                "type": "round_result",
                "round": round_id,
                "delta": result.delta,
                "t_self": result.t_self,
                "t_remote": result.t_remote,
                "snr_self": result.snr_self,
                "snr_remote": result.snr_remote,
            }
        )
        print(f"[Target] Sent round_result for round {round_id}")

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
    TargetApp().run()