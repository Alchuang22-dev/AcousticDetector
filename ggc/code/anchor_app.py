# anchor_app.py
import tkinter as tk
from tkinter import ttk
import threading
import time
import numpy as np
import sounddevice as sd
from matplotlib.figure import Figure
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
import socket

import config
import dsp_utils
import comms

class AnchorApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Anchor Node (Server) - Enhanced NCC")
        self.root.geometry("650x700")
        
        print("Warming up audio driver...")
        dsp_utils.warmup_audio()
        # [新增] 探测硬件能力
        self.hw_channels, self.hw_rate = dsp_utils.get_device_capabilities()
        print(f"Using HW: {self.hw_channels} ch, {self.hw_rate} Hz")
        
        self.comm = comms.AnchorComms()
        self.is_running = True
        self.beacon_active = False
        self.client_connected = False
        
        # [新增] 卡尔曼滤波器实例
        self.kalman = dsp_utils.KalmanFilter()
        
        self.chirp_own = dsp_utils.generate_chirp(config.ANCHOR_F_START, config.ANCHOR_F_END)
        self.chirp_target = dsp_utils.generate_chirp(config.TARGET_F_START, config.TARGET_F_END)
        
        self.playback_signal = dsp_utils.prepare_playback_signal(
            self.chirp_own * config.PLAY_GAIN, 
            config.RECORD_DURATION, 
            delay_time=0.0
        )
        
        self._setup_ui()
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        threading.Thread(target=self._server_loop, daemon=True).start()
        
    def _setup_ui(self):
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
            # 重置滤波器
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
            
            # [新增] 测量前清洗缓冲区
            self.comm.flush_input_buffer()

            # 1. 网络同步
            self.comm.send_ready()
            is_ready, client_mode = self.comm.wait_for_client_ready()
            
            if not is_ready:
                raise Exception("Client not ready")

            self.root.after(0, lambda: self.mode_label.config(text=f"Mode: {client_mode}"))

            # 2. 同步录放
            recording = sd.playrec(
                self.playback_signal, 
                samplerate=config.SAMPLE_RATE, 
                channels=1, 
                dtype='float32',
                blocking=True
            )
            audio_data = recording.flatten()
            
            # 3. 信号处理 (使用新的 NCC 算法)
            # 增加 min_delay_sec 处理近场盲区
            t_own = dsp_utils.find_peak_ncc(audio_data, self.chirp_own, min_delay_sec=config.BLIND_ZONE_DURATION)
            t_target = dsp_utils.find_peak_ncc(audio_data, self.chirp_target, min_delay_sec=config.BLIND_ZONE_DURATION)
            
            delta_anchor = t_target - t_own
            
            self.root.after(0, lambda: self.update_plot(audio_data))

            # 4. 交换数据
            delta_target = self.comm.recv_delta_target()
            if delta_target is None: return

            use_calib = (client_mode == "TEST")
            
            # 计算距离
            raw_dist = dsp_utils.calculate_distance(delta_anchor, delta_target, use_calibration=False)
            
            # 5. [新增] 卡尔曼滤波处理
            # 只有在 TEST 模式且距离合理时才应用滤波，校准模式下需要原始数据的离散性
            final_dist = raw_dist
            
            if use_calib:
                # 先应用校准参数
                calibrated_dist = dsp_utils.calculate_distance(delta_anchor, delta_target, use_calibration=True)
                # 再应用卡尔曼滤波
                if 0 <= calibrated_dist <= 50.0: # 简单的异常值过滤
                    final_dist = self.kalman.filter(calibrated_dist)
                else:
                    final_dist = calibrated_dist
            else:
                final_dist = raw_dist

            display_text = f"Distance: {final_dist:.3f} m"
            if not use_calib:
                display_text += " (Raw)"
            else:
                display_text += " (Kalman)"
                
            self.root.after(0, lambda: self.result_label.config(text=display_text))
            self.log(f"Mode:{client_mode}, DA:{delta_anchor:.4f}, DB:{delta_target:.4f} -> {final_dist:.3f}m")
            
            self.comm.send_final_distance(final_dist)
            
        except Exception as e:
            self.log(f"Error: {e}")
            self.client_connected = False
            self.beacon_active = False
            self.status_var.set("Disconnected")

    def update_plot(self, audio):
        self.ax.clear()
        self.ax.plot(audio[::10], color='gray', alpha=0.5)
        self.ax.set_title("Recorded Audio (NCC Enhanced)")
        self.canvas.draw()

    def on_close(self):
        self.is_running = False
        self.comm.close()
        self.root.destroy()

if __name__ == "__main__":
    root = tk.Tk()
    app = AnchorApp(root)
    root.mainloop()