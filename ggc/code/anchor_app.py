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
        self.root.geometry("450x400")
        
        self.comm = comms.AnchorComms()
        self.is_running = True
        self.beacon_active = False # 控制是否发送信号
        self.client_connected = False
        
        # --- 信号准备 ---
        self.chirp_own = dsp_utils.generate_chirp(config.ANCHOR_F_START, config.ANCHOR_F_END)
        self.chirp_target = dsp_utils.generate_chirp(config.TARGET_F_START, config.TARGET_F_END)
        
        # 播放缓冲：静音 + Chirp B
        silence_samples = int(config.ANCHOR_DELAY_SILENCE * config.SAMPLE_RATE)
        self.play_signal = np.concatenate([np.zeros(silence_samples), self.chirp_own])
        
        self._setup_ui()
        # 启动后台服务器线程
        threading.Thread(target=self._server_loop, daemon=True).start()
        
    def _setup_ui(self):
        frame = ttk.Frame(self.root, padding="20")
        frame.pack(fill=tk.BOTH, expand=True)
        
        ttk.Label(frame, text="Anchor Node - High Freq Band").pack(pady=5)
        
        import socket
        host_ip = socket.gethostbyname(socket.gethostname())
        ttk.Label(frame, text=f"Local IP: {host_ip} (Check Firewall!)").pack(pady=5)
        
        self.status_var = tk.StringVar(value="Status: Waiting for connection...")
        ttk.Label(frame, textvariable=self.status_var, font=("Arial", 10, "bold")).pack(pady=10)
        
        # 控制按钮
        self.btn_beacon = ttk.Button(frame, text="Start Signal Loop", command=self.toggle_beacon, state=tk.DISABLED)
        self.btn_beacon.pack(pady=10)
        
        self.log_text = tk.Text(frame, height=10, width=50)
        self.log_text.pack()

    def log(self, msg):
        self.log_text.insert(tk.END, msg + "\n")
        self.log_text.see(tk.END)

    def toggle_beacon(self):
        self.beacon_active = not self.beacon_active
        if self.beacon_active:
            self.btn_beacon.config(text="Stop Signal Loop")
            self.log(">>> Beacon Loop STARTED")
        else:
            self.btn_beacon.config(text="Start Signal Loop")
            self.log(">>> Beacon Loop STOPPED")

    def _server_loop(self):
        self.comm.start_server()
        self.log(f"Server listening on {config.PORT}...")
        
        while self.is_running:
            # 1. 连接管理
            if not self.client_connected:
                addr = self.comm.wait_for_client()
                if addr:
                    self.client_connected = True
                    self.status_var.set(f"Connected: {addr}")
                    self.log(f"Client connected: {addr}")
                    self.root.after(0, lambda: self.btn_beacon.config(state=tk.NORMAL))
                else:
                    # 等待超时，继续循环
                    continue
            
            # 2. 信号发送循环
            if self.client_connected and self.beacon_active:
                self._perform_beacon_cycle()
                time.sleep(config.BEACON_INTERVAL)
            else:
                # 如果已连接但未开启 Beacon，稍微休眠避免 CPU 占用
                time.sleep(0.1)

    def _perform_beacon_cycle(self):
        try:
            # A. 发送同步指令 SYNC
            if not self.comm.send_sync():
                self.log("Client disconnected during send.")
                self.client_connected = False
                self.root.after(0, lambda: self.btn_beacon.config(state=tk.DISABLED))
                return

            # B. 录音与播放
            rec_samples = int(config.RECORD_DURATION * config.SAMPLE_RATE)
            play_buffer = np.zeros(rec_samples)
            play_buffer[:len(self.play_signal)] = self.play_signal
            
            # 阻塞播放录音
            recording = sd.playrec(play_buffer, samplerate=config.SAMPLE_RATE, channels=1, blocking=True)
            recording = recording.flatten()
            
            # C. 计算 Delta Anchor
            # 寻找 Target 信号 (Rx)
            t_rx_target = dsp_utils.find_first_peak_time(recording, self.chirp_target)
            # 寻找 自己信号 (Tx Loopback)
            t_tx_own = dsp_utils.find_first_peak_time(recording, self.chirp_own)
            
            delta_anchor = 0
            if t_rx_target is not None and t_tx_own is not None:
                # Delta Anchor = (Rx_Target - Tx_Own)
                # 这是 Anchor 发出声音到听到 Target 回复的总时间
                delta_anchor = t_rx_target - t_tx_own
                self.log(f"Ping! Delta_A: {delta_anchor:.4f}s")
            else:
                self.log("Ping sent (No echo detected)")
                delta_anchor = -1 # 错误码

            # D. 发送结果给 Target
            self.comm.send_result(delta_anchor)
            
        except Exception as e:
            self.log(f"Beacon Error: {e}")
            self.client_connected = False

if __name__ == "__main__":
    root = tk.Tk()
    app = AnchorApp(root)
    root.mainloop()