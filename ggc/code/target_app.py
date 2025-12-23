# target_app.py
import tkinter as tk
from tkinter import ttk
import threading
import time
import numpy as np
import sounddevice as sd
from matplotlib.figure import Figure
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg

import config
import dsp_utils
import comms

class TargetApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Target Node (Client)")
        self.root.geometry("650x700")
        
        self.comm = comms.TargetComms()
        self.is_looping = False
        self.stop_event = threading.Event()
        
        # 1. 准备信号
        self.chirp_own = dsp_utils.generate_chirp(config.TARGET_F_START, config.TARGET_F_END)
        self.chirp_anchor = dsp_utils.generate_chirp(config.ANCHOR_F_START, config.ANCHOR_F_END)
        
        # 2. 构建播放缓冲区：Target 需要延迟播放
        # 前 TARGET_WAIT_TIME 秒是静音，然后才是 Chirp
        self.playback_signal = dsp_utils.prepare_playback_signal(
            self.chirp_own * config.PLAY_GAIN, 
            config.RECORD_DURATION, 
            delay_time=config.TARGET_WAIT_TIME
        )
        
        self._setup_ui()
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        
    def _setup_ui(self):
        frame = ttk.Frame(self.root, padding="10")
        frame.pack(fill=tk.BOTH, expand=True)
        
        ttk.Label(frame, text="Target Node (Client)", font=("Arial", 14, "bold")).pack(pady=5)
        
        # 连接控制区
        conn_frame = ttk.Labelframe(frame, text="Connection Setup", padding="10")
        conn_frame.pack(fill=tk.X, pady=10)
        
        ttk.Label(conn_frame, text="Anchor IP:").pack(side=tk.LEFT)
        self.ip_entry = ttk.Entry(conn_frame, width=15)
        self.ip_entry.insert(0, "192.168.1.X") # 提示用户输入局域网IP
        self.ip_entry.pack(side=tk.LEFT, padx=5)
        
        self.connect_btn = ttk.Button(conn_frame, text="Connect", command=self.connect_anchor)
        self.connect_btn.pack(side=tk.LEFT, padx=5)
        
        # 控制区
        ctrl_frame = ttk.Frame(frame)
        ctrl_frame.pack(pady=10)
        self.loop_btn = ttk.Button(ctrl_frame, text="Ready for Loop", command=self.start_loop, state=tk.DISABLED)
        self.loop_btn.pack(side=tk.LEFT, padx=5)
        self.stop_btn = ttk.Button(ctrl_frame, text="STOP", command=self.stop_loop, state=tk.DISABLED)
        self.stop_btn.pack(side=tk.LEFT, padx=5)
        
        self.result_label = ttk.Label(frame, text="Distance: -- m", font=("Arial", 20, "bold"), foreground="green")
        self.result_label.pack(pady=10)
        
        # 绘图
        self.fig = Figure(figsize=(5, 3), dpi=100)
        self.ax = self.fig.add_subplot(111)
        self.canvas = FigureCanvasTkAgg(self.fig, master=frame)
        self.canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)
        
        self.log_text = tk.Text(frame, height=8)
        self.log_text.pack(fill=tk.X, pady=5)

    def log(self, msg):
        self.log_text.insert(tk.END, msg + "\n")
        self.log_text.see(tk.END)

    def connect_anchor(self):
        ip = self.ip_entry.get()
        try:
            self.log(f"Connecting to {ip}...")
            self.comm.connect(ip)
            self.log("Connected!")
            self.connect_btn.config(state=tk.DISABLED)
            self.loop_btn.config(state=tk.NORMAL)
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

    def _loop_worker(self):
        while self.is_looping and not self.stop_event.is_set():
            if not self._run_measurement_cycle():
                time.sleep(0.5)
        
        # 循环结束恢复按钮
        self.root.after(0, lambda: self.loop_btn.config(state=tk.NORMAL))
        self.root.after(0, lambda: self.stop_btn.config(state=tk.DISABLED))

    def _run_measurement_cycle(self):
        try:
            # 1. 等待 Anchor 发起
            if not self.comm.wait_for_server_ready(): return False
            self.comm.send_ready()
            
            # 2. 同步录放 (关键修改)
            # Target 播放的信号前 0.5s 是静音，所以它会先听到 Anchor 的声音
            recording = sd.playrec(
                self.playback_signal, 
                samplerate=config.SAMPLE_RATE, 
                channels=1, 
                dtype='float32',
                blocking=True
            )
            audio_data = recording.flatten()
            
            # 3. 信号处理
            t_anchor = dsp_utils.find_signal_start_time(audio_data, self.chirp_anchor)
            t_own = dsp_utils.find_signal_start_time(audio_data, self.chirp_own)
            
            self.root.after(0, lambda: self.update_plot(audio_data))
            
            # 计算 DB (Delta Target)
            # 理论上 t_own 应该在 0.5s 左右，t_anchor 应该在 0.0s + 飞行时间 左右
            delta_target = t_own - t_anchor
            
            # 4. 发送数据
            self.comm.send_delta_target(delta_target)
            
            # 5. 接收结果
            dist = self.comm.recv_final_distance()
            if dist is not None:
                self.root.after(0, lambda: self.result_label.config(text=f"Distance: {dist:.3f} m"))
                self.log(f"DB:{delta_target:.4f} -> Dist:{dist:.3f}m")
            
            return True
        except Exception as e:
            self.log(f"Error: {e}")
            return False

    def update_plot(self, audio):
        self.ax.clear()
        self.ax.plot(audio[::10], color='orange', alpha=0.5)
        self.ax.set_title("Recorded Audio Waveform")
        self.canvas.draw()

    def on_close(self):
        self.is_looping = False
        self.stop_event.set()
        self.comm.close()
        self.root.destroy()

if __name__ == "__main__":
    root = tk.Tk()
    app = TargetApp(root)
    root.mainloop()