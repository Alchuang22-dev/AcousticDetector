import tkinter as tk
from tkinter import ttk
import threading
import time
import numpy as np
import sounddevice as sd
import scipy.io.wavfile as wavfile
from matplotlib.figure import Figure
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
import json
import os

import config
import dsp_utils
import comms
import socket

class AnchorApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Anchor Node (Server)")
        self.root.geometry("650x700")
        
        self.comm = comms.AnchorComms()
        self.is_running = True
        self.beacon_active = False
        self.client_connected = False
        
        # === 新增：加载校准参数 ===
        self.calib_A = config.DEFAULT_A
        self.calib_B = config.DEFAULT_B
        self.calib_C = config.DEFAULT_C
        self.load_calibration_params()
        # ========================

        # 1. 准备信号
        self.chirp_own = dsp_utils.generate_chirp(config.ANCHOR_F_START, config.ANCHOR_F_END)
        self.chirp_target = dsp_utils.generate_chirp(config.TARGET_F_START, config.TARGET_F_END)
        
        # 2. 构建播放缓冲区
        self.playback_signal = dsp_utils.prepare_playback_signal(
            self.chirp_own * config.PLAY_GAIN, 
            config.RECORD_DURATION, 
            delay_time=0.0
        )
        
        self._setup_ui()
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        threading.Thread(target=self._server_loop, daemon=True).start()

    def load_calibration_params(self):
        """加载二次拟合参数"""
        if os.path.exists(config.CALIBRATION_FILE):
            try:
                with open(config.CALIBRATION_FILE, 'r') as f:
                    data = json.load(f)
                    self.calib_A = data.get('A', config.DEFAULT_A)
                    self.calib_B = data.get('B', config.DEFAULT_B)
                    self.calib_C = data.get('C', config.DEFAULT_C)
                print(f"Loaded Calibration: A={self.calib_A}, B={self.calib_B}, C={self.calib_C}")
            except Exception as e:
                print(f"Error loading calibration: {e}")

    def _setup_ui(self):
        # --- UI 代码保持完全一致 ---
        frame = ttk.Frame(self.root, padding="10")
        frame.pack(fill=tk.BOTH, expand=True)
        
        ttk.Label(frame, text="Anchor Node (Server)", font=("Arial", 14, "bold")).pack(pady=5)
        
        hostname = socket.gethostname()
        local_ip = socket.gethostbyname(hostname)
        ttk.Label(frame, text=f"Host IP: {local_ip} (Tell Target this IP)", foreground="blue").pack()
        
        self.status_var = tk.StringVar(value="Status: Waiting for Target...")
        ttk.Label(frame, textvariable=self.status_var, font=("Arial", 10)).pack(pady=5)
        
        self.btn_beacon = ttk.Button(frame, text="Start Ranging Loop", command=self.toggle_beacon, state=tk.DISABLED)
        self.btn_beacon.pack(pady=10)
        
        self.result_label = ttk.Label(frame, text="Distance: -- m", font=("Arial", 20, "bold"), foreground="darkblue")
        self.result_label.pack(pady=10)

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
        self.btn_beacon.config(text="Stop Ranging" if self.beacon_active else "Start Ranging Loop")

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
                time.sleep(0.5)
            else:
                time.sleep(0.1)

    def _perform_measurement(self):
        try:
            self.comm.send_ready()
            if not self.comm.wait_for_client_ready():
                raise Exception("Client not ready")

            recording = sd.playrec(
                self.playback_signal, 
                samplerate=config.SAMPLE_RATE, 
                channels=1, 
                dtype='float32',
                blocking=True
            )
            audio_data = recording.flatten()
            
            t_own = dsp_utils.find_signal_start_time(audio_data, self.chirp_own)
            t_target = dsp_utils.find_signal_start_time(audio_data, self.chirp_target)
            
            delta_anchor = t_target - t_own
            
            self.root.after(0, lambda: self.update_plot(audio_data))

            delta_target = self.comm.recv_delta_target()
            if delta_target is None: return

            # 1. 计算原始距离
            raw_dist = dsp_utils.calculate_distance(delta_anchor, delta_target)
            
            # 2. 应用二次拟合校准
            # Dist = A*x^2 + B*x + C
            corrected_dist = (self.calib_A * (raw_dist**2)) + (self.calib_B * raw_dist) + self.calib_C
            
            # 3. 显示和发送
            self.root.after(0, lambda: self.result_label.config(text=f"Distance: {corrected_dist:.3f} m"))
            self.log(f"Raw: {raw_dist:.3f}m -> Corrected: {corrected_dist:.3f}m")
            
            self.comm.send_final_distance(corrected_dist)
            
        except Exception as e:
            self.log(f"Error: {e}")
            self.client_connected = False
            self.beacon_active = False
            self.status_var.set("Disconnected")

    def update_plot(self, audio):
        self.ax.clear()
        self.ax.plot(audio[::10], color='gray', alpha=0.5)
        self.ax.set_title("Recorded Audio Waveform")
        self.canvas.draw()

    def on_close(self):
        self.is_running = False
        self.comm.close()
        self.root.destroy()

if __name__ == "__main__":
    root = tk.Tk()
    app = AnchorApp(root)
    root.mainloop()