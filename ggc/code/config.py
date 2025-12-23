# config.py

# Audio Settings
SAMPLE_RATE = 48000
CHIRP_DURATION = 0.2      # 增加到 0.2s，让能量更强，更容易被两台电脑识别
RECORD_DURATION = 3.0     # 增加到 3.0s，双机网络延迟可能稍大，留足余量

# 频率设置 
ANCHOR_F_START = 2000
ANCHOR_F_END = 4000

TARGET_F_START = 6000
TARGET_F_END = 8000

# Timing
TARGET_WAIT_TIME = 0.5    # Target 收到指令后，延迟 0.5s 再发出声音

# Network
PORT = 20000
SPEED_OF_SOUND = 343.0
PLAY_GAIN = 0.6           # 稍微降低一点，避免笔记本喇叭破音

# 物理校准 (单位: 米)
# 这是麦克风和喇叭之间的距离，不同电脑可能不同，先设为 0
DIST_AA = 0.0 
DIST_BB = 0.0