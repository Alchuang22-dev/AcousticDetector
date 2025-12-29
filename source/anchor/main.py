# anchor/main.py
from flask import Flask, render_template, request, jsonify
from flask_socketio import SocketIO, emit
import socket
from common.logger import setup_logger
from source.anchor.logic_controller_anchor import AnchorLogic

app = Flask(__name__)
app.config['SECRET_KEY'] = 'secret!'
socketio = SocketIO(app, cors_allowed_origins="*")

logger = setup_logger("AnchorWeb")

# 全局 Controller 实例
controller = None

def broadcast_event(event_name, data):
    """供 Controller 调用的回调函数"""
    with app.app_context():
        socketio.emit(event_name, data)

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/api/health')
def health():
    return jsonify(controller.get_health_status())

@app.route('/api/ip')
def get_ip():
    hostname = socket.gethostname()
    local_ip = socket.gethostbyname(hostname)
    return jsonify({'ip': local_ip, 'hostname': hostname})

# --- SocketIO Events ---

@socketio.on('connect')
def handle_connect():
    logger.info("Web Client Connected")
    # 发送当前状态
    emit('status_update', {'connected': controller.is_connected})

@socketio.on('command')
def handle_command(json):
    cmd = json.get('cmd')
    if cmd == 'start':
        if controller.start_ranging():
            emit('server_log', {'msg': 'Ranging started'})
        else:
            emit('server_log', {'msg': 'Failed to start (Check connection)'})
    elif cmd == 'stop':
        controller.stop_ranging()
        emit('server_log', {'msg': 'Ranging stopped'})

@socketio.on('config_update')
def handle_config(data):
    controller.update_config(data)
    emit('server_log', {'msg': 'Configuration updated'})

if __name__ == '__main__':
    # 初始化业务逻辑
    controller = AnchorLogic(event_emitter=broadcast_event)
    
    print("-------------------------------------------------")
    print(" Anchor Web UI running at http://localhost:5000 ")
    print("-------------------------------------------------")
    
    socketio.run(app, host='0.0.0.0', port=5000, debug=False, allow_unsafe_werkzeug=True)