# config.py

# Audio Settings
SAMPLE_RATE = 48000
CHIRP_DURATION = 0.5     # 信号持续时间 (Matlab: 0.5)
RECORD_DURATION = 3.0    # 录音总时长 (Matlab: T * 6 = 3.0)

# 频率设置 (参考 Matlab 示例，分为两个频段避免干扰)
# Anchor: 8k - 10k
ANCHOR_F_START = 8000
ANCHOR_F_END = 10000

# Target: 12k - 14k
TARGET_F_START = 12000
TARGET_F_END = 14000

# Timing
# Target 在开始录音后，等待多久才播放声音
# 这确保了 Anchor 的声音先到达，Target 的声音后发出，互不重叠
TARGET_WAIT_TIME = CHIRP_DURATION * 3  # 1.5秒

# Network
PORT = 20000
SPEED_OF_SOUND = 343.0
PLAY_GAIN = 0.5

# 物理校准 (单位: 米)
# 设备自身的扬声器到麦克风的距离
DIST_AA = 0.05 
DIST_BB = 0.05