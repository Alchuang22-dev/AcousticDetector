# anchor_app.py
import tkinter as tk
from tkinter import ttk, messagebox
import threading
import time
import numpy as np
import sounddevice as sd
import scipy.io.wavfile as wavfile
from scipy import signal
import os
from datetime import datetime

# 绘图库
import matplotlib
matplotlib.use("TkAgg")
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
from matplotlib.figure import Figure
from comms import SpectrumFilter

import config
import dsp_utils
import comms

class AnchorApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Anchor Node (Server) - Debug Mode")
        self.root.geometry("600x700")
        
        self.comm = comms.AnchorComms()
        self.is_running = True
        self.beacon_active = False
        self.client_connected = False
        
        self.session_audio = [] 
        
        self.chirp_own = dsp_utils.generate_chirp(config.ANCHOR_F_START, config.ANCHOR_F_END)
        self.chirp_target = dsp_utils.generate_chirp(config.TARGET_F_START, config.TARGET_F_END)
        
        self._setup_ui()
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        threading.Thread(target=self._server_loop, daemon=True).start()
        
    def _setup_ui(self):
        frame = ttk.Frame(self.root, padding="10")
        frame.pack(fill=tk.BOTH, expand=True)
        
        ttk.Label(frame, text="Anchor Node (BeepBeep)", font=("Arial", 12, "bold")).pack(pady=5)
        
        import socket
        host_ip = socket.gethostbyname(socket.gethostname())
        ttk.Label(frame, text=f"Local IP: {host_ip}").pack(pady=2)
        
        self.status_var = tk.StringVar(value="Status: Waiting for connection...")
        ttk.Label(frame, textvariable=self.status_var).pack(pady=5)
        
        self.btn_beacon = ttk.Button(frame, text="Start Measurement Loop", command=self.toggle_beacon, state=tk.DISABLED)
        self.btn_beacon.pack(pady=5)
        
        self.result_label = ttk.Label(frame, text="Distance: -- m", font=("Arial", 16, "bold"), foreground="blue")
        self.result_label.pack(pady=5)

        plot_frame = ttk.LabelFrame(frame, text="Received Signal Correlation (Target Detection)", padding="5")
        plot_frame.pack(fill=tk.BOTH, expand=True, pady=5)
        
        self.fig = Figure(figsize=(5, 3), dpi=100)
        self.ax = self.fig.add_subplot(111)
        self.ax.set_title("Correlation with Target Chirp")
        self.ax.set_xlabel("Sample Index")
        self.ax.set_ylabel("Amplitude")
        self.line, = self.ax.plot([], [], 'r-')
        
        self.canvas = FigureCanvasTkAgg(self.fig, master=plot_frame)
        self.canvas.draw()
        self.canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)

        self.log_text = tk.Text(frame, height=8)
        self.log_text.pack(fill=tk.X, pady=5)

    def log(self, msg):
        self.log_text.insert(tk.END, msg + "\n")
        self.log_text.see(tk.END)

    def update_plot(self, audio_data):
        if audio_data is None or len(audio_data) == 0:
            return
        try:
            freqs, mag = SpectrumFilter.calculate_masked_spectrum(
                audio_data, 
                config.SAMPLE_RATE, 
                config.TARGET_F_START, 
                config.TARGET_F_END
            )
            self.ax.clear()
            self.ax.plot(freqs, mag, color='#007acc', linewidth=1.2)
            self.ax.set_title("Anchor View: Received Spectrum (Target Band)", fontsize=10)
            self.ax.set_xlabel("Frequency (Hz)", fontsize=8)
            self.ax.set_ylabel("Magnitude", fontsize=8)
            self.ax.grid(True, linestyle='--', alpha=0.6)
            self.ax.set_xlim(0, config.SAMPLE_RATE / 2)
            self.ax.set_ylim(0, 5000) 
            self.canvas.draw()
        except Exception as e:
            print(f"[Anchor] Plot error: {e}")

    def toggle_beacon(self):
        self.beacon_active = not self.beacon_active
        if self.beacon_active:
            self.btn_beacon.config(text="Stop Measurement Loop")
            self.log(">>> Loop STARTED")
        else:
            self.btn_beacon.config(text="Start Measurement Loop")
            self.log(">>> Loop STOPPED")

    def _server_loop(self):
        self.comm.start_server()
        self.log(f"Server listening on {config.PORT}...")
        
        while self.is_running:
            if not self.client_connected:
                addr = self.comm.wait_for_client()
                if addr:
                    self.client_connected = True
                    self.status_var.set(f"Connected: {addr}")
                    self.log(f"Client connected: {addr}")
                    self.root.after(0, lambda: self.btn_beacon.config(state=tk.NORMAL))
                continue
            
            if self.client_connected and self.beacon_active:
                self._perform_measurement()
                time.sleep(1.0)
            else:
                time.sleep(0.1)

    def _perform_measurement(self):
        try:
            # 1. 握手
            if not self.comm.send_ready(): raise Exception("Send Ready Failed")
            if not self.comm.wait_for_client_ready(): raise Exception("Wait Client Ready Failed")

            # 2. 录音与播放 (改进版)
            rec_samples = int(config.RECORD_DURATION * config.SAMPLE_RATE)
            
            # 使用 float32 兼容性更好
            # blocking=False 确保立即返回，不阻塞后续的 play
            recording = sd.rec(rec_samples, samplerate=config.SAMPLE_RATE, channels=1, dtype='float32', blocking=False)
            
            # 等待一小会儿让录音流稳定启动
            sd.sleep(100) 
            
            # 播放自己的 Chirp (非阻塞)
            chirp_to_play = self.chirp_own.astype(np.float32) * config.PLAY_GAIN 
            sd.play(chirp_to_play, config.SAMPLE_RATE, blocking=False)
            
            # --- 关键修改 ---
            # 不要使用 sd.wait()，而是强制睡眠整个录音时长。
            # 这保证了麦克风在整个 4.0 秒内都是开启的，绝对不会因为播放结束而提前关闭。
            time.sleep(config.RECORD_DURATION)
            
            # 停止所有流，确保安全
            sd.stop()
            
            audio_data = recording.flatten()
            
            # --- 调试功能 1: 保存录音片段 ---
            self.session_audio.append(audio_data)
            
            # 3. 信号处理
            t_own = dsp_utils.find_signal_start_time(audio_data, self.chirp_own)
            t_target = dsp_utils.find_signal_start_time(audio_data, self.chirp_target)
            
            # --- 调试功能 2: 更新图表 ---
            # 传入原始 audio_data 才能画出频谱
            self.root.after(0, lambda: self.update_plot(audio_data)) 

            delta_anchor = t_target - t_own
            
            # 4. 接收 Target 数据
            delta_target = self.comm.recv_delta_target()
            if delta_target is None: raise Exception("Recv Delta Target Failed")

            # 5. 计算距离
            dist = dsp_utils.calculate_distance(delta_anchor, delta_target)
            
            self.root.after(0, lambda: self.result_label.config(text=f"Distance: {dist:.3f} m"))
            self.log(f"DA:{delta_anchor:.4f} DB:{delta_target:.4f} -> {dist:.3f}m")
            
            self.comm.send_final_distance(dist)
            
        except Exception as e:
            self.log(f"Error: {e}")
            self.client_connected = False
            self.beacon_active = False
            self.root.after(0, lambda: self.btn_beacon.config(text="Start Measurement Loop", state=tk.DISABLED))

    def on_close(self):
        self.is_running = False
        self.log("Saving session audio, please wait...")
        if self.session_audio:
            try:
                full_signal = np.concatenate(self.session_audio)
                save_dir = "recordings"
                if not os.path.exists(save_dir): os.makedirs(save_dir)
                filename = f"{save_dir}/anchor_session_{datetime.now().strftime('%Y%m%d_%H%M%S')}.wav"
                wavfile.write(filename, config.SAMPLE_RATE, full_signal)
                print(f"Audio saved to {filename}")
            except Exception as e:
                print(f"Failed to save audio: {e}")
        self.comm.close()
        self.root.destroy()

if __name__ == "__main__":
    root = tk.Tk()
    app = AnchorApp(root)
    root.mainloop()