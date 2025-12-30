# anchor_app.py
import tkinter as tk
from tkinter import ttk
import threading
import time
import numpy as np
from matplotlib.figure import Figure
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
import socket

import config
import dsp_utils
import comms
import audio_io # 引入新引擎

class AnchorApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Anchor Node (Server) - Mono Engine")
        self.root.geometry("650x700")
        
        # 1. 初始化新音频引擎
        self.audio = audio_io.AudioEngine()
        self.audio.start()
        
        self.comm = comms.AnchorComms()
        self.is_running = True
        self.beacon_active = False
        self.client_connected = False
        self.kalman = dsp_utils.KalmanFilter()
        
        self.chirp_own = dsp_utils.generate_chirp(config.ANCHOR_F_START, config.ANCHOR_F_END)
        self.chirp_target = dsp_utils.generate_chirp(config.TARGET_F_START, config.TARGET_F_END)
        
        self._setup_ui()
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        threading.Thread(target=self._server_loop, daemon=True).start()
        
        # 启动波形刷新定时器
        self._update_waveform_loop()

    # ... (_setup_ui, log, toggle_beacon, _server_loop 保持不变) ...
    def _setup_ui(self):
        # 请直接复用之前的 UI 代码
        frame = ttk.Frame(self.root, padding="10")
        frame.pack(fill=tk.BOTH, expand=True)
        ttk.Label(frame, text="Anchor Node (Server)", font=("Arial", 14, "bold")).pack(pady=5)
        hostname = socket.gethostname()
        local_ip = socket.gethostbyname(hostname)
        ttk.Label(frame, text=f"Host IP: {local_ip}", foreground="blue").pack()
        self.status_var = tk.StringVar(value="Status: Waiting for Target...")
        ttk.Label(frame, textvariable=self.status_var, font=("Arial", 10)).pack(pady=5)
        self.btn_beacon = ttk.Button(frame, text="Start Ranging Loop", command=self.toggle_beacon, state=tk.DISABLED)
        self.btn_beacon.pack(pady=10)
        self.result_label = ttk.Label(frame, text="Distance: -- m", font=("Arial", 20, "bold"), foreground="darkblue")
        self.result_label.pack(pady=10)
        self.mode_label = ttk.Label(frame, text="Mode: --", font=("Arial", 10), foreground="gray")
        self.mode_label.pack()
        self.fig = Figure(figsize=(5, 3), dpi=100)
        self.ax = self.fig.add_subplot(111)
        self.canvas = FigureCanvasTkAgg(self.fig, master=frame)
        self.canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)
        self.log_text = tk.Text(frame, height=8)
        self.log_text.pack(fill=tk.X, pady=5)

    def log(self, msg):
        self.log_text.insert(tk.END, msg + "\n")
        self.log_text.see(tk.END)

    def toggle_beacon(self):
        self.beacon_active = not self.beacon_active
        if self.beacon_active:
            self.kalman = dsp_utils.KalmanFilter()
            self.btn_beacon.config(text="Stop Ranging")
        else:
            self.btn_beacon.config(text="Start Ranging Loop")

    def _server_loop(self):
        self.comm.start_server()
        self.log(f"Server started on port {config.PORT}")
        while self.is_running:
            if not self.client_connected:
                addr = self.comm.wait_for_client()
                if addr:
                    self.client_connected = True
                    self.status_var.set(f"Connected to: {addr}")
                    self.root.after(0, lambda: self.btn_beacon.config(state=tk.NORMAL))
                continue
            if self.client_connected and self.beacon_active:
                self._perform_measurement()
                time.sleep(0.6) 
            else:
                time.sleep(0.1)

    def _perform_measurement(self):
        try:
            dsp_utils.reload_calibration()
            self.comm.flush_input_buffer()
            self.comm.send_ready()
            is_ready, client_mode = self.comm.wait_for_client_ready()
            if not is_ready: raise Exception("Client not ready")
            self.root.after(0, lambda: self.mode_label.config(text=f"Mode: {client_mode}"))

            # [修改] 使用 AudioEngine 进行测量
            # 注意：这里传入的是纯 Chirp 信号，AudioEngine 会处理补零和录音
            raw_recording = self.audio.measure_precision_sequence(
                signal_to_play=self.chirp_own * config.PLAY_GAIN, 
                delay_seconds=0.0, 
                rec_duration_seconds=config.RECORD_DURATION
            )
            
            if len(raw_recording) == 0: return

            # [修改] 传入频率范围，启用带通滤波
            # Anchor 找自己 (ANCHOR_F_START ~ ANCHOR_F_END)
            t_own = dsp_utils.find_peak_ncc(
                raw_recording, self.chirp_own, 
                min_delay_sec=config.BLIND_ZONE_DURATION,
                f_range=(config.ANCHOR_F_START, config.ANCHOR_F_END)
            )
            
            # Anchor 找 Target (TARGET_F_START ~ TARGET_F_END)
            t_target = dsp_utils.find_peak_ncc(
                raw_recording, self.chirp_target, 
                min_delay_sec=config.BLIND_ZONE_DURATION,
                f_range=(config.TARGET_F_START, config.TARGET_F_END)
            )
            
            delta_anchor = t_target - t_own
            
            # 交换数据
            delta_target = self.comm.recv_delta_target()
            if delta_target is None: return

            use_calib = (client_mode == "TEST")
            raw_dist = dsp_utils.calculate_distance(delta_anchor, delta_target, use_calibration=False)
            
            final_dist = raw_dist
            if use_calib:
                calibrated_dist = dsp_utils.calculate_distance(delta_anchor, delta_target, use_calibration=True)
                if 0 <= calibrated_dist <= 50.0:
                    final_dist = self.kalman.filter(calibrated_dist)
                else:
                    final_dist = calibrated_dist

            display_text = f"Distance: {final_dist:.3f} m" + (" (Raw)" if not use_calib else " (Kalman)")
            self.root.after(0, lambda: self.result_label.config(text=display_text))
            self.log(f"DA:{delta_anchor:.4f}, DB:{delta_target:.4f} -> {final_dist:.3f}m")
            self.comm.send_final_distance(final_dist)
            
        except Exception as e:
            self.log(f"Error: {e}")
            self.client_connected = False
            self.beacon_active = False
            self.status_var.set("Disconnected")

    def _update_waveform_loop(self):
        """从 AudioEngine 队列读取数据并刷新 UI"""
        if not self.is_running: return
        try:
            # 只取最新的一帧显示
            data = None
            while not self.audio.rx_queue.empty():
                data = self.audio.rx_queue.get_nowait()
            
            if data is not None:
                self.ax.clear()
                # 降采样显示
                self.ax.plot(data[::10], color='gray', alpha=0.5)
                self.ax.set_title("Real-time Monitor")
                self.canvas.draw()
        except: pass
        self.root.after(100, self._update_waveform_loop)

    def on_close(self):
        self.is_running = False
        self.audio.stop()
        self.comm.close()
        self.root.destroy()

if __name__ == "__main__":
    root = tk.Tk()
    app = AnchorApp(root)
    root.mainloop()