# common/net_transport.py
import socket
import json
import threading
from .logger import setup_logger

logger = setup_logger("NetTransport")

class BaseSocket:
    """Socket 基础类，处理 JSON 收发"""
    def send_json(self, sock, data_dict):
        try:
            msg = json.dumps(data_dict).encode('utf-8')
            # 简单的长度前缀协议可以避免粘包，但这里简化为直接发送
            # 实际生产中建议使用 struct.pack('I', len(msg)) + msg
            sock.sendall(msg)
        except Exception as e:
            logger.error(f"Send Error: {e}")

    def recv_json(self, sock):
        try:
            # 简化版接收，假设数据包不大且不会拆包
            data = sock.recv(4096)
            if not data: return None
            return json.loads(data.decode('utf-8'))
        except json.JSONDecodeError:
            logger.warning("Received invalid JSON")
            return None
        except Exception as e:
            logger.error(f"Recv Error: {e}")
            return None

class AnchorServer(BaseSocket):
    def __init__(self, port):
        self.port = port
        self.server_sock = None
        self.client_conn = None
        self.running = False

    def start(self, on_client_connected):
        """
        启动监听
        on_client_connected: 回调函数(conn, addr)
        """
        self.server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.server_sock.bind(('0.0.0.0', self.port))
        self.server_sock.listen(1)
        self.running = True
        
        logger.info(f"Anchor listening on port {self.port}")
        
        def accept_loop():
            while self.running:
                try:
                    conn, addr = self.server_sock.accept()
                    self.client_conn = conn
                    logger.info(f"Target connected: {addr}")
                    if on_client_connected:
                        on_client_connected(conn, addr)
                except Exception as e:
                    if self.running: logger.error(f"Accept Error: {e}")

        threading.Thread(target=accept_loop, daemon=True).start()

    def send_to_target(self, data_dict):
        if self.client_conn:
            self.send_json(self.client_conn, data_dict)

class TargetClient(BaseSocket):
    def __init__(self):
        self.sock = None

    def connect(self, ip, port):
        try:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.sock.settimeout(5.0)
            self.sock.connect((ip, port))
            self.sock.settimeout(None) # 恢复阻塞模式
            logger.info(f"Connected to Anchor {ip}:{port}")
            return True
        except Exception as e:
            logger.error(f"Connection Failed: {e}")
            return False

    def send_to_anchor(self, data_dict):
        if self.sock:
            self.send_json(self.sock, data_dict)
            
    def recv_from_anchor(self):
        if self.sock:
            return self.recv_json(self.sock)
        return None