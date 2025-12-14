# target_app.py
import tkinter as tk
from tkinter import ttk
import threading
import numpy as np
import sounddevice as sd
import time
import config
import dsp_utils
import comms

class TargetApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Target Node (Client)")
        self.root.geometry("500x450")
        
        self.comm = comms.TargetComms()
        self.is_looping = False
        self.stop_event = threading.Event()
        
        # --- 信号准备 ---
        self.chirp_own = dsp_utils.generate_chirp(config.TARGET_F_START, config.TARGET_F_END)
        self.chirp_anchor = dsp_utils.generate_chirp(config.ANCHOR_F_START, config.ANCHOR_F_END)
        
        # 播放缓冲：Target 收到 SYNC 后立即播放
        rec_samples = int(config.RECORD_DURATION * config.SAMPLE_RATE)
        self.play_buffer = np.zeros(rec_samples)
        # 稍微延迟一点点播放，避免和 Anchor 的声音完全重叠（虽然是正交的，但为了波形好看）
        start_idx = int(0.1 * config.SAMPLE_RATE) 
        self.play_buffer[start_idx : start_idx + len(self.chirp_own)] = self.chirp_own
        
        self._setup_ui()
        
    def _setup_ui(self):
        frame = ttk.Frame(self.root, padding="20")
        frame.pack(fill=tk.BOTH, expand=True)
        
        # 连接区域
        conn_frame = ttk.Labelframe(frame, text="Connection", padding="10")
        conn_frame.pack(fill=tk.X, pady=5)
        
        ttk.Label(conn_frame, text="Anchor IP:").pack(side=tk.LEFT)
        self.ip_entry = ttk.Entry(conn_frame, width=15)
        self.ip_entry.insert(0, "192.168.1.X") # 提示用户输入局域网IP
        self.ip_entry.pack(side=tk.LEFT, padx=5)
        
        self.connect_btn = ttk.Button(conn_frame, text="Connect", command=self.connect_anchor)
        self.connect_btn.pack(side=tk.LEFT, padx=5)
        
        # 控制区域
        ctrl_frame = ttk.Labelframe(frame, text="Measurement", padding="10")
        ctrl_frame.pack(fill=tk.X, pady=5)
        
        self.measure_btn = ttk.Button(ctrl_frame, text="Single Measure", command=self.measure_once, state=tk.DISABLED)
        self.measure_btn.pack(side=tk.LEFT, padx=5)
        
        self.loop_btn = ttk.Button(ctrl_frame, text="Loop Measure", command=self.start_loop, state=tk.DISABLED)
        self.loop_btn.pack(side=tk.LEFT, padx=5)
        
        self.stop_btn = ttk.Button(ctrl_frame, text="STOP", command=self.stop_loop, state=tk.DISABLED)
        self.stop_btn.pack(side=tk.LEFT, padx=5)
        
        # 结果显示
        self.result_label = ttk.Label(frame, text="Distance: -- m", font=("Arial", 20, "bold"))
        self.result_label.pack(pady=20)
        
        self.log_text = tk.Text(frame, height=8)
        self.log_text.pack(fill=tk.X)

    def log(self, msg):
        self.log_text.insert(tk.END, msg + "\n")
        self.log_text.see(tk.END)

    def connect_anchor(self):
        ip = self.ip_entry.get()
        try:
            self.comm.connect(ip)
            self.log(f"Connected to {ip}")
            self.measure_btn.config(state=tk.NORMAL)
            self.loop_btn.config(state=tk.NORMAL)
            self.connect_btn.config(state=tk.DISABLED)
        except Exception as e:
            self.log(f"Connection Failed: {e}\nCheck Firewall & IP!")

    def measure_once(self):
        self.log("Waiting for Anchor signal...")
        threading.Thread(target=self._run_measurement_cycle, args=(False,), daemon=True).start()

    def start_loop(self):
        self.is_looping = True
        self.stop_event.clear()
        self.loop_btn.config(state=tk.DISABLED)
        self.stop_btn.config(state=tk.NORMAL)
        self.measure_btn.config(state=tk.DISABLED)
        threading.Thread(target=self._loop_worker, daemon=True).start()

    def stop_loop(self):
        self.is_looping = False
        self.stop_event.set()
        self.log("Stopping loop...")

    def _loop_worker(self):
        while self.is_looping and not self.stop_event.is_set():
            success = self._run_measurement_cycle(is_loop=True)
            if not success and self.is_looping:
                # 如果失败（例如超时），稍微等待再试
                time.sleep(0.5)
        
        # 恢复按钮状态
        self.root.after(0, lambda: self.loop_btn.config(state=tk.NORMAL))
        self.root.after(0, lambda: self.stop_btn.config(state=tk.DISABLED))
        self.root.after(0, lambda: self.measure_btn.config(state=tk.NORMAL))

    def _run_measurement_cycle(self, is_loop):
        """执行一次完整的测量周期：等待SYNC -> 录音 -> 计算"""
        try:
            # 1. 等待 Anchor 的 SYNC 信号
            # 如果是单次测量，超时时间设短一点以便反馈用户
            # 如果是循环测量，超时时间设长一点容错
            timeout = 3.0 if not is_loop else 5.0
            
            if not self.comm.wait_for_sync(timeout):
                if not is_loop:
                    self.log("Error: Anchor not started (Timeout)")
                return False

            # 2. 收到 SYNC，立即录音并播放 Chirp A
            recording = sd.playrec(self.play_buffer, samplerate=config.SAMPLE_RATE, channels=1, blocking=True)
            recording = recording.flatten()
            
            # 3. 接收 Anchor 的计算结果
            res = self.comm.recv_result()
            if not res or res.get("val", -1) < 0:
                self.log("Anchor failed to measure")
                return False
            
            delta_anchor = res["val"]
            
            # 4. 本地计算
            t_tx_own = dsp_utils.find_first_peak_time(recording, self.chirp_own)
            t_rx_anchor = dsp_utils.find_first_peak_time(recording, self.chirp_anchor)
            
            if t_tx_own is None or t_rx_anchor is None:
                self.log("Local signal detection failed")
                return False
                
            # Delta Target = (Tx_Own - Rx_Anchor)
            # 这是 Target 听到 Anchor 后，过了多久才发出自己的声音
            delta_target = t_tx_own - t_rx_anchor
            
            dist = dsp_utils.calculate_distance(delta_target, delta_anchor)
            
            # 结果展示
            msg = f"DA:{delta_anchor:.4f} DT:{delta_target:.4f} -> {dist:.3f}m"
            self.log(msg)
            self.root.after(0, lambda: self.result_label.config(text=f"Distance: {dist:.3f} m"))
            
            return True
            
        except Exception as e:
            self.log(f"Error: {e}")
            return False

if __name__ == "__main__":
    root = tk.Tk()
    app = TargetApp(root)
    root.mainloop()