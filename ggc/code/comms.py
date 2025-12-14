# comms.py
import socket
import json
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
        # 设置超时，这样 accept 不会永远卡住，允许主循环检查其他状态
        self.server_socket.settimeout(1.0) 

    def wait_for_client(self):
        try:
            self.conn, self.addr = self.server_socket.accept()
            self.conn.settimeout(None) # 连接建立后，恢复阻塞模式或按需设置
            return self.addr
        except socket.timeout:
            return None
        except Exception as e:
            print(f"Accept error: {e}")
            return None

    def send_sync(self):
        """发送同步信号，告诉 Target 开始录音"""
        if self.conn:
            try:
                self.conn.sendall("SYNC\n".encode())
                return True
            except:
                self.conn = None
                return False
        return False

    def send_result(self, delta_t):
        if self.conn:
            try:
                msg = json.dumps({"type": "RESULT", "val": delta_t}) + "\n"
                self.conn.sendall(msg.encode())
            except:
                pass

    def close(self):
        if self.conn: self.conn.close()
        self.server_socket.close()

class TargetComms:
    def __init__(self):
        self.client_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.client_socket.settimeout(5.0) # 连接超时设置
        
    def connect(self, ip):
        self.client_socket.connect((ip, config.PORT))

    def wait_for_sync(self, timeout=None):
        """等待 Anchor 的 SYNC 信号"""
        self.client_socket.settimeout(timeout)
        try:
            # 简单读取，实际生产环境建议使用 buffer 累积处理
            data = self.client_socket.recv(1024).decode().strip()
            if "SYNC" in data:
                return True
            return False
        except socket.timeout:
            return False
        except:
            return False

    def recv_result(self):
        try:
            self.client_socket.settimeout(5.0)
            data = self.client_socket.recv(4096).decode().strip()
            # 处理可能粘包的情况，取最后一条 JSON
            lines = data.split('\n')
            for line in lines:
                if "RESULT" in line:
                    return json.loads(line)
            return None
        except:
            return None
            
    def close(self):
        self.client_socket.close()