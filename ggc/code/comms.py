# comms.py
import socket
import numpy as np # 需要安装 numpy: pip install numpy
import config

# ==========================================
# 新增：频谱处理工具类 (用于单机测试分离视觉信号)
# ==========================================
class SpectrumFilter:
    @staticmethod
    def calculate_masked_spectrum(audio_data, fs, f_start, f_end):
        """
        计算音频数据的频谱，并只保留 [f_start, f_end] 频段的幅值。
        其余频段强制置为 0，以便在波形图上只看到对方的信号。
        """
        if len(audio_data) == 0:
            return np.array([]), np.array([])

        # 1. 计算 FFT (实数 FFT)
        # rfft 返回复数数组，表示频域信息
        fft_data = np.fft.rfft(audio_data)
        
        # 2. 计算对应的频率轴
        # rfftfreq 返回每个点对应的频率值
        freqs = np.fft.rfftfreq(len(audio_data), 1.0 / fs)
        
        # 3. 计算幅值 (Magnitude)
        magnitude = np.abs(fft_data)
        
        # 4. 创建掩膜 (Mask)
        # 只保留 f_start 到 f_end 之间的频率，其他设为 False
        mask = (freqs >= f_start) & (freqs <= f_end)
        
        # 5. 应用掩膜
        # 将不在范围内的频率幅值设为 0
        masked_magnitude = np.where(mask, magnitude, 0)
        
        return freqs, masked_magnitude

# ==========================================
# 原有的通信类 (保持不变)
# ==========================================
class AnchorComms:
    def __init__(self):
        self.server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.conn = None
        self.addr = None

    def start_server(self):
        self.server_socket.bind(('0.0.0.0', config.PORT))
        self.server_socket.listen(1)
        self.server_socket.settimeout(1.0) 

    def wait_for_client(self):
        try:
            self.conn, self.addr = self.server_socket.accept()
            self.conn.settimeout(None) # 恢复阻塞模式
            return self.addr
        except socket.timeout:
            return None
        except Exception as e:
            print(f"Accept error: {e}")
            return None

    def send_ready(self):
        if self.conn:
            try:
                self.conn.sendall(b'Server Ready\n')
                return True
            except:
                return False
        return False

    def wait_for_client_ready(self):
        if self.conn:
            try:
                msg = self.conn.recv(1024).decode().strip()
                return "Client Ready" in msg
            except:
                return False
        return False

    def recv_delta_target(self):
        if self.conn:
            try:
                data = self.conn.recv(1024).decode().strip()
                return float(data)
            except:
                return None
        return None

    def send_final_distance(self, dist):
        if self.conn:
            try:
                self.conn.sendall(f"{dist:.4f}\n".encode())
            except:
                pass

    def close(self):
        if self.conn: self.conn.close()
        self.server_socket.close()

class TargetComms:
    def __init__(self):
        self.client_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.client_socket.settimeout(5.0)
        
    def connect(self, ip):
        self.client_socket.connect((ip, config.PORT))

    def wait_for_server_ready(self):
        try:
            data = self.client_socket.recv(1024).decode().strip()
            return "Server Ready" in data
        except:
            return False

    def send_ready(self):
        try:
            self.client_socket.sendall(b'Client Ready\n')
            return True
        except:
            return False

    def send_delta_target(self, delta_t):
        try:
            self.client_socket.sendall(str(delta_t).encode())
            return True
        except:
            return False

    def recv_final_distance(self):
        try:
            data = self.client_socket.recv(1024).decode().strip()
            return float(data)
        except:
            return None
            
    def close(self):
        self.client_socket.close()