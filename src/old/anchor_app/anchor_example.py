# anchor_app.py
import tkinter as tk
from tkinter import ttk
import threading
import time
import numpy as np
import sounddevice as sd
import config
import dsp_utils
import comms

class AnchorApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Anchor Node (Server)")
        self.root.geometry("450x450")
        
        self.comm = comms.AnchorComms()
        self.is_running = True
        self.beacon_active = False
        self.client_connected = False
        
        # --- 信号准备 ---
        self.chirp_own = dsp_utils.generate_chirp(config.ANCHOR_F_START, config.ANCHOR_F_END)
        self.chirp_target = dsp_utils.generate_chirp(config.TARGET_F_START, config.TARGET_F_END)
        
        self._setup_ui()
        threading.Thread(target=self._server_loop, daemon=True).start()
        
    def _setup_ui(self):
        frame = ttk.Frame(self.root, padding="20")
        frame.pack(fill=tk.BOTH, expand=True)
        
        ttk.Label(frame, text="Anchor Node (BeepBeep)").pack(pady=5)
        
        import socket
        host_ip = socket.gethostbyname(socket.gethostname())
        ttk.Label(frame, text=f"Local IP: {host_ip}").pack(pady=5)
        
        self.status_var = tk.StringVar(value="Status: Waiting for connection...")
        ttk.Label(frame, textvariable=self.status_var, font=("Arial", 10, "bold")).pack(pady=10)
        
        self.btn_beacon = ttk.Button(frame, text="Start Measurement Loop", command=self.toggle_beacon, state=tk.DISABLED)
        self.btn_beacon.pack(pady=10)
        
        self.result_label = ttk.Label(frame, text="Distance: -- m", font=("Arial", 16, "bold"))
        self.result_label.pack(pady=10)

        self.log_text = tk.Text(frame, height=10, width=50)
        self.log_text.pack()

    def log(self, msg):
        self.log_text.insert(tk.END, msg + "\n")
        self.log_text.see(tk.END)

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
                time.sleep(1.0) # 测量间隔
            else:
                time.sleep(0.1)

    def _perform_measurement(self):
        try:
            # 1. 握手
            # 发送 Ready
            if not self.comm.send_ready(): raise Exception("Send Ready Failed")
            # 等待 Client Ready
            if not self.comm.wait_for_client_ready(): raise Exception("Wait Client Ready Failed")

            # 2. 录音与播放 (严格时序)
            self.log("Recording...")
            rec_samples = int(config.RECORD_DURATION * config.SAMPLE_RATE)
            
            # 启动非阻塞录音
            recording = sd.rec(rec_samples, samplerate=config.SAMPLE_RATE, channels=1, dtype='float64')
            
            # 稍微等待确保录音流启动 (可选)
            sd.sleep(100)
            
            # 播放自己的声音
            sd.play(self.chirp_own, config.SAMPLE_RATE)
            sd.wait() # 等待播放结束
            
            # 等待录音结束 (Matlab: pause(T*6))
            # sd.rec 是后台运行的，我们需要等待它填满 buffer
            sd.wait() 
            
            # 3. 信号处理
            audio_data = recording.flatten()
            
            # 找自己的信号 (tA1)
            t_own = dsp_utils.find_signal_start_time(audio_data, self.chirp_own)
            # 找 Target 的信号 (tA3)
            t_target = dsp_utils.find_signal_start_time(audio_data, self.chirp_target)
            
            # Delta A = (收到 Target - 自己发出)
            delta_anchor = t_target - t_own
            self.log(f"Delta A: {delta_anchor:.4f}s")

            # 4. 接收 Target 的数据
            delta_target = self.comm.recv_delta_target()
            if delta_target is None: raise Exception("Recv Delta Target Failed")
            self.log(f"Delta B (from Target): {delta_target:.4f}s")

            # 5. 计算距离
            dist = dsp_utils.calculate_distance(delta_anchor, delta_target)
            
            self.root.after(0, lambda: self.result_label.config(text=f"Distance: {dist:.3f} m"))
            self.log(f"Result: {dist:.3f} m")
            
            # (可选) 发回给 Target
            self.comm.send_final_distance(dist)
            
        except Exception as e:
            self.log(f"Error: {e}")
            self.client_connected = False
            self.beacon_active = False
            self.root.after(0, lambda: self.btn_beacon.config(text="Start Measurement Loop", state=tk.DISABLED))

if __name__ == "__main__":
    root = tk.Tk()
    app = AnchorApp(root)
    root.mainloop()