import socket
import struct
import time
import numpy as np
import config

# ==========================================
# 1. 频谱处理工具类 (保留你原有的功能)
# ==========================================
class SpectrumFilter:
    @staticmethod
    def calculate_masked_spectrum(audio_data, fs, f_start, f_end):
        """
        计算音频数据的频谱，并只保留 [f_start, f_end] 频段的幅值。
        """
        if len(audio_data) == 0:
            return np.array([]), np.array([])

        # 1. 计算 FFT
        fft_data = np.fft.rfft(audio_data)
        
        # 2. 计算频率轴
        freqs = np.fft.rfftfreq(len(audio_data), 1.0 / fs)
        
        # 3. 计算幅值
        magnitude = np.abs(fft_data)
        
        # 4. 创建掩膜
        mask = (freqs >= f_start) & (freqs <= f_end)
        
        # 5. 应用掩膜
        masked_magnitude = np.where(mask, magnitude, 0)
        
        return freqs, masked_magnitude

# ==========================================
# 2. Anchor 通信类 (服务端 - 修复协议与方法)
# ==========================================
class AnchorComms:
    def __init__(self):
        self.server_socket = None
        self.client_socket = None
        self.client_addr = None

    def start_server(self):
        """
        启动服务器监听。
        确保此方法与 __init__ 同级缩进。
        """
        self.server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        # 允许端口复用，防止重启程序报错
        self.server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.server_socket.bind(('0.0.0.0', config.PORT))
        self.server_socket.listen(1)
        # 设置非阻塞，防止界面卡死
        self.server_socket.settimeout(0.2) 

    def wait_for_client(self):
        """尝试接受客户端连接 (非阻塞)"""
        if not self.server_socket:
            return None
        try:
            client, addr = self.server_socket.accept()
            self.client_socket = client
            self.client_addr = addr
            # 连接建立后，客户端socket设为阻塞或较长超时，保证数据传输稳定
            self.client_socket.settimeout(5.0) 
            return addr
        except socket.timeout:
            return None
        except OSError:
            return None

    def send_ready(self):
        """发送 Ready 信号 (二进制)"""
        if self.client_socket:
            try:
                self.client_socket.sendall(config.CMD_READY)
                return True
            except:
                self.client_socket = None # 标记连接断开
                return False
        return False

    def wait_for_client_ready(self):
        """等待客户端回复 Ready (二进制)"""
        if not self.client_socket: return False
        try:
            data = self.client_socket.recv(1)
            return data == config.CMD_READY
        except Exception:
            return False

    def recv_delta_target(self):
        """接收 Target 计算的时间差 (double)"""
        if not self.client_socket: return None
        try:
            # 1. 先读命令头
            cmd = self.client_socket.recv(1)
            if cmd != config.CMD_DELTA: return None
            
            # 2. 再读8字节的double
            data = self.client_socket.recv(8)
            if len(data) < 8: return None
            
            # 解析二进制浮点数
            delta = struct.unpack('!d', data)[0]
            return delta
        except Exception:
            return None

    def send_final_distance(self, dist):
        """发送最终距离给 Target"""
        if self.client_socket:
            try:
                # 打包：命令头 + 8字节double
                msg = config.CMD_FINAL_DIST + struct.pack('!d', dist)
                self.client_socket.sendall(msg)
            except:
                pass

    def close(self):
        if self.client_socket:
            try: self.client_socket.close()
            except: pass
        if self.server_socket:
            try: self.server_socket.close()
            except: pass

# ==========================================
# 3. Target 通信类 (客户端 - 修复协议)
# ==========================================
class TargetComms:
    def __init__(self):
        self.sock = None

    def connect(self, ip):
        """连接到 Anchor"""
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.sock.settimeout(5.0)
        self.sock.connect((ip, config.PORT))

    def wait_for_server_ready(self):
        """等待 Anchor 发送 Ready"""
        if not self.sock: return False
        try:
            data = self.sock.recv(1)
            if not data: return False
            return data == config.CMD_READY
        except Exception:
            return False

    def send_ready(self):
        """回复 Ready"""
        if self.sock:
            try:
                self.sock.sendall(config.CMD_READY)
                return True
            except:
                return False
        return False

    def send_delta_target(self, delta):
        """发送计算出的时间差 (二进制)"""
        if self.sock:
            try:
                msg = config.CMD_DELTA + struct.pack('!d', delta)
                self.sock.sendall(msg)
                return True
            except:
                return False
        return False

    def recv_final_distance(self):
        """接收最终距离"""
        if not self.sock: return None
        try:
            cmd = self.sock.recv(1)
            if cmd != config.CMD_FINAL_DIST: return None
            
            data = self.sock.recv(8)
            if len(data) < 8: return None
            
            dist = struct.unpack('!d', data)[0]
            return dist
        except Exception:
            return None

    def close(self):
        if self.sock:
            try: self.sock.close()
            except: pass