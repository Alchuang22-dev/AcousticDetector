# config.py

# Audio Settings
SAMPLE_RATE = 48000
CHIRP_DURATION = 0.1     
# 将录音时长增加到 4.0 秒，确保足够容纳延迟
RECORD_DURATION = 2.0    

# 频率设置 
ANCHOR_F_START = 2000
ANCHOR_F_END = 4000

TARGET_F_START = 6000
TARGET_F_END = 8000

# Timing
TARGET_WAIT_TIME = 0.5  # 保持不变

# Network
PORT = 20000
SPEED_OF_SOUND = 343.0
PLAY_GAIN = 0.8 #稍微调大一点音量，防止太小听不见

# 物理校准 (单位: 米)
DIST_AA = 0.05 
DIST_BB = 0.05