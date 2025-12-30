# comms.py
import socket
import numpy as np
import config
import struct

class SpectrumFilter:
    @staticmethod
    def calculate_masked_spectrum(audio_data, fs, f_start, f_end):
        if len(audio_data) == 0: return np.array([]), np.array([])
        fft_data = np.fft.rfft(audio_data)
        freqs = np.fft.rfftfreq(len(audio_data), 1.0 / fs)
        magnitude = np.abs(fft_data)
        mask = (freqs >= f_start) & (freqs <= f_end)
        masked_magnitude = np.where(mask, magnitude, 0)
        return freqs, masked_magnitude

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
            self.conn.settimeout(None)
            # 增加 TCP_NODELAY 以减少延迟
            self.conn.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            return self.addr
        except socket.timeout:
            return None
        except Exception as e:
            print(f"Accept error: {e}")
            return None

    def flush_input_buffer(self):
        """[新增] 清空 socket 接收缓冲区，防止旧数据干扰"""
        if not self.conn: return
        try:
            self.conn.settimeout(0.005) # 极短超时
            while True:
                data = self.conn.recv(4096)
                if not data: break
        except (socket.timeout, BlockingIOError, OSError):
            pass
        finally:
            self.conn.settimeout(None)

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
                if "Client Ready" in msg:
                    parts = msg.split("|")
                    mode = parts[1] if len(parts) > 1 else "TEST"
                    return True, mode
            except:
                pass
        return False, None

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
        self.client_socket.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)

    def wait_for_server_ready(self):
        try:
            data = self.client_socket.recv(1024).decode().strip()
            return "Server Ready" in data
        except:
            return False

    def send_ready(self, mode="TEST"):
        try:
            msg = f"Client Ready|{mode}\n"
            self.client_socket.sendall(msg.encode())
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