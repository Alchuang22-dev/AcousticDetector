# common/net_transport.py
import socket
import json
import threading
from .logger import setup_logger

logger = setup_logger("NetTransport")

class BaseSocket:
    """
    [高刷新率优化版] 
    使用 '\n' 作为消息分隔符，彻底解决 TCP 粘包问题。
    不再需要 time.sleep 来防止 crash。
    """
    def __init__(self):
        self.recv_buffer = b"" # 增加内部缓冲区，用于暂存未读完的数据

    def send_json(self, sock, data_dict):
        try:
            # 1. 转 JSON
            json_str = json.dumps(data_dict)
            # 2. [关键] 加上换行符作为结束标记
            msg = (json_str + "\n").encode('utf-8')
            sock.sendall(msg)
        except Exception as e:
            logger.error(f"Send Error: {e}")

    def recv_json(self, sock):
        """
        [关键] 支持从粘包数据流中拆分出单条 JSON
        """
        try:
            while True:
                # 1. 检查缓冲区里有没有完整的换行符
                if b'\n' in self.recv_buffer:
                    # 找到第一条完整消息
                    msg_bytes, self.recv_buffer = self.recv_buffer.split(b'\n', 1)
                    if not msg_bytes: continue # 跳过空行
                    return json.loads(msg_bytes.decode('utf-8'))
                
                # 2. 如果没有完整消息，继续从网络读数据追加到缓冲区
                chunk = sock.recv(4096)
                if not chunk: return None # 连接关闭
                self.recv_buffer += chunk
                
        except json.JSONDecodeError:
            logger.warning("Received invalid JSON (Packet corruption?)")
            return None
        except Exception as e:
            logger.error(f"Recv Error: {e}")
            return None

class AnchorServer(BaseSocket):
    def __init__(self, port):
        super().__init__() # 初始化 buffer
        self.port = port
        self.server_sock = None
        self.client_conn = None
        self.running = False

    def start(self, on_client_connected):
        self.server_sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.server_sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        # [优化] 禁用 Nagle 算法，降低小包延迟，对 20Hz 很重要
        self.server_sock.setsockopt(socket.SOL_TCP, socket.TCP_NODELAY, 1)
        self.server_sock.bind(('0.0.0.0', self.port))
        self.server_sock.listen(1)
        self.running = True
        logger.info(f"Anchor listening on port {self.port}")
        
        def accept_loop():
            while self.running:
                try:
                    conn, addr = self.server_sock.accept()
                    conn.setsockopt(socket.SOL_TCP, socket.TCP_NODELAY, 1) # Client 连接也禁用 Nagle
                    self.client_conn = conn
                    # 重置缓冲区
                    self.recv_buffer = b"" 
                    logger.info(f"Target connected: {addr}")
                    if on_client_connected: on_client_connected(conn, addr)
                except Exception as e:
                    if self.running: logger.error(f"Accept Error: {e}")
        threading.Thread(target=accept_loop, daemon=True).start()

    def send_to_target(self, data_dict):
        if self.client_conn: self.send_json(self.client_conn, data_dict)

class TargetClient(BaseSocket):
    def __init__(self):
        super().__init__()
        self.sock = None

    def connect(self, ip, port):
        try:
            self.sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
            self.sock.settimeout(5.0)
            self.sock.setsockopt(socket.SOL_TCP, socket.TCP_NODELAY, 1) # 禁用 Nagle
            self.sock.connect((ip, port))
            self.sock.settimeout(None)
            self.recv_buffer = b""
            logger.info(f"Connected to Anchor {ip}:{port}")
            return True
        except Exception as e:
            logger.error(f"Connection Failed: {e}")
            return False

    def send_to_anchor(self, data_dict):
        if self.sock: self.send_json(self.sock, data_dict)
            
    def recv_from_anchor(self):
        if self.sock: return self.recv_json(self.sock)
        return None