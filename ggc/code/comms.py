# comms.py
import socket
import json
import config

class AnchorComms:
    """锚节点通信类：作为服务端"""
    def __init__(self):
        self.server_socket = None
        self.conn = None
        self.addr = None

    def start_server(self):
        """启动监听"""
        self.server_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        # 允许端口复用，防止重启程序时报错 "Address already in use"
        self.server_socket.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        self.server_socket.bind(('0.0.0.0', config.PORT))
        self.server_socket.listen(1)

    def wait_for_client(self):
        """阻塞等待客户端连接"""
        if not self.server_socket:
            raise Exception("Server not started")
        self.conn, self.addr = self.server_socket.accept()
        return self.addr

    def recv_command(self):
        """接收指令"""
        if not self.conn:
            return None
        try:
            data = self.conn.recv(config.BUFFER_SIZE)
            if not data:
                return None
            return data.decode().strip()
        except Exception:
            return None

    def send_result(self, data_dict):
        """发送结果 (JSON格式)"""
        if self.conn:
            try:
                json_str = json.dumps(data_dict)
                self.conn.sendall(json_str.encode())
            except Exception as e:
                print(f"Send error: {e}")

    def close(self):
        """关闭连接"""
        if self.conn:
            self.conn.close()
            self.conn = None
        if self.server_socket:
            self.server_socket.close()
            self.server_socket = None


class TargetComms:
    """目标设备通信类：作为客户端"""
    def __init__(self):
        self.client_socket = None

    def connect(self, ip):
        """连接到锚节点"""
        self.client_socket = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        self.client_socket.settimeout(5) # 设置连接超时
        self.client_socket.connect((ip, config.PORT))
        self.client_socket.settimeout(None) # 连接后恢复阻塞模式或按需设置

    def send_command(self, cmd_str):
        """发送指令"""
        if self.client_socket:
            self.client_socket.sendall(cmd_str.encode())

    def recv_response(self):
        """接收响应 (JSON格式)"""
        if self.client_socket:
            data = self.client_socket.recv(config.BUFFER_SIZE)
            if not data:
                return None
            return json.loads(data.decode())
        return None

    def close(self):
        """关闭连接"""
        if self.client_socket:
            self.client_socket.close()
            self.client_socket = None