# target_app.py
import tkinter as tk
from tkinter import ttk
import threading
import time
import numpy as np
import sounddevice as sd
import config
import dsp_utils
import comms

class TargetApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Target Node (Client)")
        self.root.geometry("450x450")
        
        self.comm = comms.TargetComms()
        self.is_looping = False
        self.stop_event = threading.Event()
        
        # --- 信号准备 ---
        self.chirp_own = dsp_utils.generate_chirp(config.TARGET_F_START, config.TARGET_F_END)
        self.chirp_anchor = dsp_utils.generate_chirp(config.ANCHOR_F_START, config.ANCHOR_F_END)
        
        self._setup_ui()
        
    def _setup_ui(self):
        frame = ttk.Frame(self.root, padding="20")
        frame.pack(fill=tk.BOTH, expand=True)
        
        ttk.Label(frame, text="Target Node (BeepBeep)").pack(pady=5)
        
        conn_frame = ttk.Labelframe(frame, text="Connection", padding="10")
        conn_frame.pack(fill=tk.X, pady=5)
        
        ttk.Label(conn_frame, text="Anchor IP:").pack(side=tk.LEFT)
        self.ip_entry = ttk.Entry(conn_frame, width=15)
        self.ip_entry.insert(0, "127.0.0.1") 
        self.ip_entry.pack(side=tk.LEFT, padx=5)
        
        self.connect_btn = ttk.Button(conn_frame, text="Connect", command=self.connect_anchor)
        self.connect_btn.pack(side=tk.LEFT, padx=5)
        
        self.loop_btn = ttk.Button(frame, text="Start Loop Mode", command=self.start_loop, state=tk.DISABLED)
        self.loop_btn.pack(pady=10)
        
        self.stop_btn = ttk.Button(frame, text="STOP", command=self.stop_loop, state=tk.DISABLED)
        self.stop_btn.pack(pady=5)
        
        self.result_label = ttk.Label(frame, text="Distance: -- m", font=("Arial", 16, "bold"))
        self.result_label.pack(pady=10)
        
        self.log_text = tk.Text(frame, height=10)
        self.log_text.pack(fill=tk.X)

    def log(self, msg):
        self.log_text.insert(tk.END, msg + "\n")
        self.log_text.see(tk.END)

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
            # 1. 等待 Server Ready
            if not self.comm.wait_for_server_ready(): return False
            
            # 2. 发送 Client Ready
            self.comm.send_ready()
            
            # 3. 录音与延时播放 (关键时序)
            self.log("Recording...")
            rec_samples = int(config.RECORD_DURATION * config.SAMPLE_RATE)
            
            # 启动非阻塞录音
            recording = sd.rec(rec_samples, samplerate=config.SAMPLE_RATE, channels=1, dtype='float64')
            
            # === 关键: 等待 Anchor 先说完 ===
            # Matlab: pause(T * 3)
            time.sleep(config.TARGET_WAIT_TIME)
            
            # 播放自己的声音
            sd.play(self.chirp_own, config.SAMPLE_RATE)
            sd.wait() # 等待播放结束
            
            # 等待录音结束
            sd.wait()
            
            # 4. 信号处理
            audio_data = recording.flatten()
            
            # 找 Anchor 的信号 (tB1)
            t_anchor = dsp_utils.find_signal_start_time(audio_data, self.chirp_anchor)
            # 找 自己的信号 (tB2)
            t_own = dsp_utils.find_signal_start_time(audio_data, self.chirp_own)
            
            # Delta B = (自己发出 - 收到 Anchor)
            delta_target = t_own - t_anchor
            self.log(f"Delta B: {delta_target:.4f}s")
            
            # 5. 发送结果给 Anchor
            self.comm.send_delta_target(delta_target)
            
            # 6. (可选) 接收最终距离用于显示
            dist = self.comm.recv_final_distance()
            if dist is not None:
                self.root.after(0, lambda: self.result_label.config(text=f"Distance: {dist:.3f} m"))
            
            return True
            
        except Exception as e:
            self.log(f"Error: {e}")
            return False

if __name__ == "__main__":
    root = tk.Tk()
    app = TargetApp(root)
    root.mainloop()