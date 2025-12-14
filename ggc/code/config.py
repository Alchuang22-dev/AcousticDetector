# config.py
import numpy as np

# --- 声学参数 ---
SAMPLE_RATE = 48000       # 采样率
CHIRP_DURATION = 0.05     # Chirp信号持续时间 (秒)，越短FPS越高，但能量越低
F_START = 2000            # Chirp起始频率 (Hz)
F_END = 6000              # Chirp结束频率 (Hz)
SOUND_SPEED = 343.0       # 声速 (m/s)

# --- 录音与调度参数 ---
# 录音总时长需要覆盖：信号发出 + 传播时间 + 锚节点处理延迟 + 回传传播时间
RECORD_DURATION = 1.0     # 每次测距录音时长 (秒)
ANCHOR_DELAY = 0.2        # 锚节点在开始录音后，延迟多久播放声音 (秒)
                          # 必须大于Target声音到达Anchor的时间，避免重叠

# --- 网络参数 ---
PORT = 9999               # 通信端口
BUFFER_SIZE = 1024        # 网络缓冲区大小