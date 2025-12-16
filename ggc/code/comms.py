# comms.py
import socket
import config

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
        """步骤1: 发送 Server Ready"""
        if self.conn:
            try:
                self.conn.sendall(b'Server Ready\n')
                return True
            except:
                return False
        return False

    def wait_for_client_ready(self):
        """步骤2: 等待 Client Ready"""
        if self.conn:
            try:
                msg = self.conn.recv(1024).decode().strip()
                return "Client Ready" in msg
            except:
                return False
        return False

    def recv_delta_target(self):
        """步骤3: 接收 Target 计算的时间差"""
        if self.conn:
            try:
                data = self.conn.recv(1024).decode().strip()
                return float(data)
            except:
                return None
        return None

    def send_final_distance(self, dist):
        """(可选) 将最终距离发回给 Target 显示"""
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