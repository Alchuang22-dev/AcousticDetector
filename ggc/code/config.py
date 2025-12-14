# config.py

# Audio Settings
SAMPLE_RATE = 48000
DURATION = 0.15          # Chirp 信号长度
RECORD_DURATION = 2.0    # 录音时长 (适当加长以容纳网络延迟)

# Orthogonal Signals (正交信号)
# Target 使用低频段
TARGET_F_START = 15000
TARGET_F_END = 18000

# Anchor 使用高频段
ANCHOR_F_START = 19000
ANCHOR_F_END = 22000

# Timing
BEACON_INTERVAL = 1.5      # Anchor 循环发送信号的间隔 (秒)
ANCHOR_DELAY_SILENCE = 0.5 # Anchor 录音前的一小段静音

# Network
PORT = 65432
SPEED_OF_SOUND = 343.0