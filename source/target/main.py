# target/main.py
from flask import Flask, render_template, request, jsonify
from flask_socketio import SocketIO, emit
import socket
from common.logger import setup_logger
from source.target.logic_controller_target import TargetLogic

app = Flask(__name__)
app.config['SECRET_KEY'] = 'target_secret'
socketio = SocketIO(app, cors_allowed_origins="*")

logger = setup_logger("TargetWeb")
controller = None

def broadcast_event(event_name, data):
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
    try:
        # 获取本机在局域网的IP
        s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        s.connect(("8.8.8.8", 80))
        local_ip = s.getsockname()[0]
        s.close()
    except:
        local_ip = "127.0.0.1"
    return jsonify({'ip': local_ip, 'hostname': hostname})

# --- SocketIO Events ---

@socketio.on('connect_anchor')
def handle_connect_anchor(data):
    target_ip = data.get('ip')
    if controller.connect_to_anchor(target_ip):
        emit('server_log', {'msg': f'Successfully connected to {target_ip}'})
        emit('status_update', {'connected': True})
    else:
        emit('server_log', {'msg': f'Failed to connect to {target_ip}'})
        emit('status_update', {'connected': False})

@socketio.on('disconnect_anchor')
def handle_disconnect():
    controller.disconnect()
    emit('status_update', {'connected': False})

@socketio.on('config_update')
def handle_config(data):
    controller.update_config(data)
    emit('server_log', {'msg': 'Config updated'})

if __name__ == '__main__':
    controller = TargetLogic(event_emitter=broadcast_event)
    
    print("-------------------------------------------------")
    print(" Target Web UI running at http://localhost:5001 ")
    print(" (Target uses port 5001 to avoid conflict)      ")
    print("-------------------------------------------------")
    
    # Target 默认跑在 5001 端口，方便在一台电脑上同时测试 Anchor(5000)
    socketio.run(app, host='0.0.0.0', port=5001, debug=False, allow_unsafe_werkzeug=True)