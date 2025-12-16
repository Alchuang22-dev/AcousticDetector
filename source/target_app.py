import tkinter as tk
from tkinter import ttk
import sounddevice as sd
import numpy as np
import scipy.signal as signal
import socket
import threading
import json
import time

# --- 配置参数 (需与Anchor保持一致) ---
SAMPLE_RATE = 44100
CHIRP_DURATION = 0.05
F_START = 2000
F_END = 6000
SOUND_SPEED = 34300  # cm/s
REC_DURATION = 1.0   # 录音时长

# Target特有配置：延迟发声 (实现"后发声")
TARGET_DELAY_SEC = 0.3 

class BeepBeepTarget:
    def __init__(self, root):
        self.root = root
        self.root.title("IoT Acoustic Ranging - Target Node (Mobile)")
        self.root.geometry("600x500")
        
        # 状态变量
        self.client_socket = None
        self.is_ranging = False
        self.history = [] # 记录历史数据用于绘图或导出
        
        # 信号准备
        self.chirp_signal = self.generate_chirp()
        # Target发送的信号 = [静音(0.3s) + Chirp]
        # 这样保证 Target 在 Anchor 之后发声
        self.emission_signal = np.concatenate([
            np.zeros(int(SAMPLE_RATE * TARGET_DELAY_SEC)), 
            self.chirp_signal
        ])
        
        self.setup_ui()

    def generate_chirp(self):
        t = np.linspace(0, CHIRP_DURATION, int(SAMPLE_RATE * CHIRP_DURATION))
        return signal.chirp(t, f0=F_START, f1=F_END, t1=CHIRP_DURATION, method='linear')

    def setup_ui(self):
        # 连接设置
        conn_frame = ttk.LabelFrame(self.root, text="连接设置")
        conn_frame.pack(fill="x", padx=10, pady=5)
        
        ttk.Label(conn_frame, text="Anchor IP:").pack(side="left", padx=5)
        self.ent_ip = ttk.Entry(conn_frame)
        self.ent_ip.insert(0, "127.0.0.1") # 默认本机，测试用
        self.ent_ip.pack(side="left", padx=5)
        
        self.btn_connect = ttk.Button(conn_frame, text="连接Anchor", command=self.connect_to_anchor)
        self.btn_connect.pack(side="left", padx=5)

        # 测距控制
        ctrl_frame = ttk.LabelFrame(self.root, text="测距操作")
        ctrl_frame.pack(fill="x", padx=10, pady=5)
        
        self.btn_start = ttk.Button(ctrl_frame, text="单次测距", command=self.run_one_measurement, state="disabled")
        self.btn_start.pack(side="left", padx=5, pady=5)
        
        # 结果显示
        res_frame = ttk.LabelFrame(self.root, text="实时距离")
        res_frame.pack(fill="both", expand=True, padx=10, pady=5)
        
        self.lbl_result = ttk.Label(res_frame, text="-- cm", font=("Helvetica", 56, "bold"))
        self.lbl_result.pack(expand=True)
        
        # 调试信息
        self.lbl_debug = ttk.Label(res_frame, text="Delta Ta: -- | Delta Tb: --")
        self.lbl_debug.pack(side="bottom", pady=5)

        # 日志
        self.txt_log = tk.Text(self.root, height=6)
        self.txt_log.pack(fill="x", padx=10, pady=5)

    def log(self, msg):
        self.txt_log.insert(tk.END, f"{msg}\n")
        self.txt_log.see(tk.END)

    def connect_to_anchor(self):
        ip = self.ent_ip.get()
        port = 8888
        try:
            self.client_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.client_socket.settimeout(5) # 连接超时
            self.client_socket.connect((ip, port))
            self.log(f"成功连接到 Anchor ({ip})")
            self.btn_start.config(state="normal")
            self.btn_connect.config(state="disabled")
        except Exception as e:
            self.log(f"连接失败: {e}")

    def run_one_measurement(self):
        """执行一次完整的BeepBeep测距流程"""
        if not self.client_socket: return
        
        # 在独立线程运行，防止阻塞UI
        threading.Thread(target=self._measurement_thread, daemon=True).start()

    def _measurement_thread(self):
        try:
            # 1. 发送开始指令给Anchor
            # 注意：网络发送会有延迟，为了让两边录音尽量重叠，发送后立即开始录音
            self.client_socket.sendall(b"START_RANGING")
            
            # 2. 执行声波收发 (Target端)
            # 这里的 emission_signal 前面有静音，所以是"后发声"
            delta_t_B = self.perform_acoustic_sensing()
            
            # 3. 接收Anchor测得的 Delta_t_A
            data = self.client_socket.recv(1024)
            if not data:
                self.log("未收到Anchor数据")
                return
                
            response = json.loads(data.decode('utf-8'))
            delta_t_A = response.get("delta_t", 0)
            
            # 4. 计算距离
            # 公式 D = c/2 * (Delta_A - Delta_B)
            # Delta_A = (A收到B - A收到A) -> 大区间
            # Delta_B = (B收到B - B收到A) -> 小区间 (因为B后发声，所以B收到B是在最后，B收到A是在最前)
            
            distance = (SOUND_SPEED / 2.0) * (delta_t_A - delta_t_B)
            
            # 简单的异常值过滤 (负值或过大)
            if distance < 0:
                self.log(f"计算异常(负距离): Ta={delta_t_A:.5f}, Tb={delta_t_B:.5f}")
                distance = 0
            
            # 5. 更新UI 和 发送结果给Anchor显示
            self.update_ui(distance, delta_t_A, delta_t_B)
            self.client_socket.sendall(f"RESULT:{distance}".encode('utf-8'))
            
        except Exception as e:
            self.log(f"测距过程出错: {e}")

    def perform_acoustic_sensing(self):
        """
        播放含延迟的信号，并录音。
        Target视角：
        1. 应该先听到 Anchor的声音 (Peak 1)
        2. 然后听到 自己的声音 (Peak 2)
        """
        # 填充尾部静音以适应录音总时长
        out_signal = np.concatenate([
            self.emission_signal, 
            np.zeros(int(SAMPLE_RATE * REC_DURATION) - len(self.emission_signal))
        ])
        
        # 开始录音播放
        recording = sd.playrec(out_signal, samplerate=SAMPLE_RATE, channels=1, dtype='float64')
        sd.wait()
        
        recording = recording.flatten()
        
        # 互相关处理
        correlation = signal.correlate(recording, self.chirp_signal, mode='valid')
        peaks, _ = signal.find_peaks(np.abs(correlation), height=np.max(np.abs(correlation))*0.3, distance=int(SAMPLE_RATE*0.05))
        
        delta_sample = 0
        if len(peaks) >= 2:
            sorted_peaks = np.sort(peaks)
            
            # 对Target来说：
            # 第一个峰值是 Anchor的声音 (t_B1)
            # 第二个峰值是 自己发出的声音 (t_B3)
            idx_tB1 = sorted_peaks[0]
            idx_tB3 = sorted_peaks[1]
            
            delta_sample = idx_tB3 - idx_tB1
        else:
            self.log("信号分析失败：未检测到两个峰值")
            
        return delta_sample / SAMPLE_RATE

    def update_ui(self, dist, ta, tb):
        def _update():
            self.lbl_result.configure(text=f"{dist:.2f} cm")
            self.lbl_debug.configure(text=f"Ta: {ta*1000:.1f}ms | Tb: {tb*1000:.1f}ms")
            self.log(f"测量完成: {dist:.2f}cm")
        self.root.after(0, _update)

if __name__ == "__main__":
    root = tk.Tk()
    app = BeepBeepTarget(root)
    root.mainloop()