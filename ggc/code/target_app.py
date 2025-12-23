# target_app.py
import tkinter as tk
from tkinter import ttk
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

class TargetApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Target Node (Client) - Debug Mode")
        self.root.geometry("600x700")
        
        self.comm = comms.TargetComms()
        self.is_looping = False
        self.stop_event = threading.Event()
        
        # --- 调试数据 ---
        self.session_audio = []
        
        # --- 信号准备 ---
        self.chirp_own = dsp_utils.generate_chirp(config.TARGET_F_START, config.TARGET_F_END)
        self.chirp_anchor = dsp_utils.generate_chirp(config.ANCHOR_F_START, config.ANCHOR_F_END)
        
        self._setup_ui()
        
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        
    def _setup_ui(self):
        frame = ttk.Frame(self.root, padding="10")
        frame.pack(fill=tk.BOTH, expand=True)
        
        ttk.Label(frame, text="Target Node (BeepBeep)", font=("Arial", 12, "bold")).pack(pady=5)
        
        conn_frame = ttk.Labelframe(frame, text="Connection", padding="5")
        conn_frame.pack(fill=tk.X, pady=5)
        
        ttk.Label(conn_frame, text="Anchor IP:").pack(side=tk.LEFT)
        self.ip_entry = ttk.Entry(conn_frame, width=15)
        self.ip_entry.insert(0, "127.0.0.1") 
        self.ip_entry.pack(side=tk.LEFT, padx=5)
        
        self.connect_btn = ttk.Button(conn_frame, text="Connect", command=self.connect_anchor)
        self.connect_btn.pack(side=tk.LEFT, padx=5)
        
        ctrl_frame = ttk.Frame(frame)
        ctrl_frame.pack(pady=5)
        self.loop_btn = ttk.Button(ctrl_frame, text="Start Loop", command=self.start_loop, state=tk.DISABLED)
        self.loop_btn.pack(side=tk.LEFT, padx=5)
        self.stop_btn = ttk.Button(ctrl_frame, text="STOP", command=self.stop_loop, state=tk.DISABLED)
        self.stop_btn.pack(side=tk.LEFT, padx=5)
        
        self.result_label = ttk.Label(frame, text="Distance: -- m", font=("Arial", 16, "bold"), foreground="green")
        self.result_label.pack(pady=5)
        
        # --- 绘图区域 ---
        plot_frame = ttk.LabelFrame(frame, text="Received Signal Correlation (Anchor Detection)", padding="5")
        plot_frame.pack(fill=tk.BOTH, expand=True, pady=5)
        
        self.fig = Figure(figsize=(5, 3), dpi=100)
        self.ax = self.fig.add_subplot(111)
        self.ax.set_title("Correlation with Anchor Chirp")
        self.ax.set_xlabel("Sample Index")
        self.ax.set_ylabel("Amplitude")
        self.line, = self.ax.plot([], [], 'b-') # 蓝色线
        
        self.canvas = FigureCanvasTkAgg(self.fig, master=plot_frame)
        self.canvas.draw()
        self.canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)
        
        self.log_text = tk.Text(frame, height=8)
        self.log_text.pack(fill=tk.X, pady=5)

    def log(self, msg):
        self.log_text.insert(tk.END, msg + "\n")
        self.log_text.see(tk.END)

    def update_plot(self, audio_data):
        """
        更新绘图界面：显示接收到的信号频谱。
        Target 端只关注 Anchor 发送的频率范围。
        :param audio_data: 原始录音数据 (List or Numpy Array)
        """
        if audio_data is None or len(audio_data) == 0:
            return

        try:
            # 1. 计算频谱，并只保留 Anchor 频率段 (ANCHOR_F_START ~ ANCHOR_F_END)
            freqs, mag = SpectrumFilter.calculate_masked_spectrum(
                audio_data, 
                config.SAMPLE_RATE, 
                config.ANCHOR_F_START, 
                config.ANCHOR_F_END
            )

            # 2. 清除上一帧图像
            self.ax.clear()

            # 3. 绘制频谱 (使用不同的颜色区分)
            self.ax.plot(freqs, mag, color='#e05a2b', linewidth=1.2)

            # 4. 设置图表样式
            self.ax.set_title("Target View: Received Spectrum (Anchor Band)", fontsize=10)
            self.ax.set_xlabel("Frequency (Hz)", fontsize=8)
            self.ax.set_ylabel("Magnitude", fontsize=8)
            self.ax.grid(True, linestyle='--', alpha=0.6)

            # 5. 固定坐标轴范围
            self.ax.set_xlim(0, config.SAMPLE_RATE / 2)
            self.ax.set_ylim(0, 5000) # 根据实际信号强度调整

            # 6. 刷新画布
            self.canvas.draw()

        except Exception as e:
            print(f"[Target] Plot error: {e}")

    def connect_anchor(self):
        ip = self.ip_entry.get()
        try:
            self.comm.connect(ip)
            self.log(f"Connected to {ip}")
            self.loop_btn.config(state=tk.NORMAL)
            self.connect_btn.config(state=tk.DISABLED)
        except Exception as e:
            self.log(f"Connection Failed: {e}")

    def start_loop(self):
        self.is_looping = True
        self.stop_event.clear()
        self.loop_btn.config(state=tk.DISABLED)
        self.stop_btn.config(state=tk.NORMAL)
        threading.Thread(target=self._loop_worker, daemon=True).start()

    def stop_loop(self):
        self.is_looping = False
        self.stop_event.set()
        self.log("Stopping loop...")

    def _loop_worker(self):
        while self.is_looping and not self.stop_event.is_set():
            success = self._run_measurement_cycle()
            if not success:
                time.sleep(0.5)
        
        self.root.after(0, lambda: self.loop_btn.config(state=tk.NORMAL))
        self.root.after(0, lambda: self.stop_btn.config(state=tk.DISABLED))

    def _run_measurement_cycle(self):
        try:
            # 1. Wait Ready
            if not self.comm.wait_for_server_ready(): return False
            self.comm.send_ready()
            
            # 2. Record & Play
            rec_samples = int(config.RECORD_DURATION * config.SAMPLE_RATE)
            recording = sd.rec(rec_samples, samplerate=config.SAMPLE_RATE, channels=1, dtype='float64')
            
            time.sleep(config.TARGET_WAIT_TIME)
            chirp_to_play = self.chirp_own * config.PLAY_GAIN 
            sd.play(chirp_to_play, config.SAMPLE_RATE)
            sd.wait()
            sd.wait()
            
            audio_data = recording.flatten()
            
            # --- 调试功能 1: 保存录音 ---
            self.session_audio.append(audio_data)
            
            # 3. Process
            t_anchor = dsp_utils.find_signal_start_time(audio_data, self.chirp_anchor)
            t_own = dsp_utils.find_signal_start_time(audio_data, self.chirp_own)
            
            # --- 调试功能 2: 更新图表 ---
            # 只计算与 Anchor 信号的互相关
            corr_display = signal.correlate(audio_data, self.chirp_anchor, mode='valid')
            corr_display = np.abs(corr_display)
            self.root.after(0, lambda: self.update_plot(audio_data))
            
            delta_target = t_own - t_anchor
            
            # 4. Send & Recv
            self.comm.send_delta_target(delta_target)
            dist = self.comm.recv_final_distance()
            
            if dist is not None:
                self.root.after(0, lambda: self.result_label.config(text=f"Distance: {dist:.3f} m"))
                self.log(f"Dist: {dist:.3f} m")
            
            return True
            
        except Exception as e:
            self.log(f"Error: {e}")
            return False

    def on_close(self):
        self.is_looping = False
        self.stop_event.set()
        self.log("Saving session audio...")
        
        if self.session_audio:
            try:
                full_signal = np.concatenate(self.session_audio)
                save_dir = "recordings"
                if not os.path.exists(save_dir):
                    os.makedirs(save_dir)
                filename = f"{save_dir}/target_session_{datetime.now().strftime('%Y%m%d_%H%M%S')}.wav"
                wavfile.write(filename, config.SAMPLE_RATE, full_signal.astype(np.float32))
                print(f"Audio saved to {filename}")
            except Exception as e:
                print(f"Failed to save audio: {e}")
        
        self.comm.close()
        self.root.destroy()

if __name__ == "__main__":
    root = tk.Tk()
    app = TargetApp(root)
    root.mainloop()