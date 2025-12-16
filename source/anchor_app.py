import tkinter as tk
from tkinter import ttk
import sounddevice as sd
import numpy as np
import scipy.signal as signal
import socket
import threading
import time
import json

# --- 配置参数 ---
SAMPLE_RATE = 44100  # 采样率
CHIRP_DURATION = 0.05 # Chirp信号持续时间 (秒)
F_START = 2000       # 起始频率 (Hz)
F_END = 6000         # 终止频率 (Hz)
SOUND_SPEED = 34300  # 声速 (cm/s)
REC_DURATION = 1.0   # 每次测距录音时长 (秒) - 根据最大测量距离调整

class BeepBeepAnchor:
    def __init__(self, root):
        self.root = root
        self.root.title("IoT Acoustic Ranging - Anchor Node")
        self.root.geometry("600x450")
        
        # 状态变量
        self.is_running = False
        self.conn = None
        self.server_socket = None
        self.last_distance = 0.0
        
        # 生成Chirp信号 (用于发送和做匹配滤波器)
        self.chirp_signal = self.generate_chirp()
        
        # 初始化UI
        self.setup_ui()
        
        # 启动网络线程
        self.net_thread = threading.Thread(target=self.start_server, daemon=True)
        self.net_thread.start()

    def generate_chirp(self):
        """生成线性调频信号(Chirp) """
        t = np.linspace(0, CHIRP_DURATION, int(SAMPLE_RATE * CHIRP_DURATION))
        # scipy.signal.chirp 用于生成扫频信号
        chirp = signal.chirp(t, f0=F_START, f1=F_END, t1=CHIRP_DURATION, method='linear')
        return chirp

    def setup_ui(self):
        # 顶部控制区
        control_frame = ttk.LabelFrame(self.root, text="控制面板")
        control_frame.pack(fill="x", padx=10, pady=5)
        
        self.lbl_status = ttk.Label(control_frame, text="等待Target连接...", foreground="red")
        self.lbl_status.pack(side="left", padx=10)
        
        # 结果显示区
        result_frame = ttk.LabelFrame(self.root, text="测距结果")
        result_frame.pack(fill="both", expand=True, padx=10, pady=5)
        
        self.lbl_distance = ttk.Label(result_frame, text="0.00 cm", font=("Helvetica", 48))
        self.lbl_distance.pack(expand=True)
        
        # 日志区
        log_frame = ttk.LabelFrame(self.root, text="系统日志")
        log_frame.pack(fill="x", padx=10, pady=5)
        self.txt_log = tk.Text(log_frame, height=8)
        self.txt_log.pack(fill="x")

    def log(self, msg):
        self.txt_log.insert(tk.END, f"{msg}\n")
        self.txt_log.see(tk.END)

    def start_server(self):
        """启动TCP服务器等待Target连接 [cite: 64]"""
        HOST = '0.0.0.0' # 监听所有网卡
        PORT = 8888
        
        self.server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.server_socket.bind((HOST, PORT))
        self.server_socket.listen(1)
        
        self.log(f"Server监听中: {PORT}...")
        
        while True:
            try:
                conn, addr = self.server_socket.accept()
                self.conn = conn
                self.log(f"Target已连接: {addr}")
                self.root.after(0, lambda: self.lbl_status.configure(text="Target已连接", foreground="green"))
                
                # 开始处理通信循环
                self.handle_connection()
            except Exception as e:
                self.log(f"连接错误: {e}")

    def handle_connection(self):
        """处理与Target的测距流程"""
        while self.conn:
            try:
                # 1. 等待Target发起的开始信号 (为了同步，通常由Target发起请求)
                data = self.conn.recv(1024)
                if not data: break
                
                cmd = data.decode('utf-8')
                if cmd == "START_RANGING":
                    # 2. 执行声波收发
                    delta_t_A = self.perform_acoustic_sensing()
                    
                    # 3. 发送本端的时间差给Target (Target计算距离) 
                    # 或者接收Target的时间差由Anchor计算。这里演示Anchor发送数据。
                    # 根据BeepBeep原理，Anchor需要 t_A3 - t_A1
                    msg = json.dumps({"delta_t": delta_t_A})
                    self.conn.sendall(msg.encode('utf-8'))
                    
                elif cmd.startswith("RESULT:"):
                    # 接收Target计算好的距离并显示
                    dist = float(cmd.split(":")[1])
                    self.update_display(dist)
                    
            except Exception as e:
                self.log(f"通信异常: {e}")
                break
        
        self.log("连接断开")
        self.conn = None
        self.root.after(0, lambda: self.lbl_status.configure(text="等待连接...", foreground="red"))

    def perform_acoustic_sensing(self):
        """
        执行音频收发并进行信号处理 [cite: 50, 51]
        1. 播放Chirp
        2. 录制音频（包含自己发出的和Target回应的）
        3. 计算 t_A3 - t_A1
        """
        # 填充静音以适应录音长度
        out_signal = np.concatenate([self.chirp_signal, np.zeros(int(SAMPLE_RATE * REC_DURATION) - len(self.chirp_signal))])
        
        # 全双工录音播放：sd.playrec 会同时开始播放和录音
        # 注意：这在某些声卡上可能需要 ASIO 驱动才能做到极低延迟，但BeepBeep算法本身能抵消启动延迟
        recording = sd.playrec(out_signal, samplerate=SAMPLE_RATE, channels=1, dtype='float64')
        sd.wait() # 等待完成
        
        recording = recording.flatten()
        
        # --- 信号处理 ---
        # 计算互相关以找到信号峰值
        correlation = signal.correlate(recording, self.chirp_signal, mode='valid')
        lags = signal.correlation_lags(len(recording), len(self.chirp_signal), mode='valid')
        
        # 寻找峰值
        # 我们期望找到两个峰值：
        # 1. 自己的麦克风听到自己的喇叭 (t_A1) [cite: 41]
        # 2. 自己的麦克风听到Target的回应 (t_A3) [cite: 46]
        
        peaks, _ = signal.find_peaks(np.abs(correlation), height=np.max(np.abs(correlation))*0.3, distance=int(SAMPLE_RATE*0.05))
        
        delta_sample = 0
        if len(peaks) >= 2:
            # 取最显著的前两个峰值（按时间排序）
            sorted_peaks = np.sort(peaks)
            
            # 第一个峰值是 t_A1 (自听), 第二个是 t_A3 (Target的回应)
            idx_tA1 = sorted_peaks[0]
            idx_tA3 = sorted_peaks[1]
            
            delta_sample = idx_tA3 - idx_tA1
            
            # 调试：打印检测到的时延
            # self.log(f"Peaks found at: {sorted_peaks}, Delta Samples: {delta_sample}")
        else:
            self.log("错误: 未检测到足够的声波峰值 (环境太吵或距离太远?)")
            
        # 返回时间差 (秒)
        return delta_sample / SAMPLE_RATE

    def update_display(self, distance):
        """更新界面显示"""
        self.root.after(0, lambda: self.lbl_distance.configure(text=f"{distance:.2f} cm"))

if __name__ == "__main__":
    root = tk.Tk()
    app = BeepBeepAnchor(root)
    root.mainloop()