# config.py
import os

# Audio Settings
SAMPLE_RATE = 48000
CHIRP_DURATION = 0.05
RECORD_DURATION = 0.3

# 频率设置 
ANCHOR_F_START = 2000
ANCHOR_F_END = 4000

TARGET_F_START = 6000
TARGET_F_END = 8000

# Timing
TARGET_WAIT_TIME = 0.15
# [新增] 近场盲区 (秒)。防止直接耦合的电信号或极近的反射误触发
BLIND_ZONE_DURATION = 0.005 

# Network
PORT = 20000
SPEED_OF_SOUND = 343.0
# [优化] 提高增益以应对远距离，但需注意不要削波
PLAY_GAIN = 0.8 

# 物理校准
DIST_AA = 0.0 
DIST_BB = 0.0

# 路径设置
RESULT_DIR = "results"
CALIBRATION_FILE = "calibration_data.json"
CALIBRATION_RAW_FILE = "calibration_raw.json"

# 校准设置
CALIBRATION_SAMPLES = 5         
CALIBRATION_DIFF_THRESHOLD = 0.2 

# 默认校准参数 (y = x)
DEFAULT_COEFF_A = 0.0
DEFAULT_COEFF_B = 1.0
DEFAULT_COEFF_C = 0.0

# [新增] 卡尔曼滤波器参数
# R: 测量噪声协方差 (越大越不信任测量值，越平滑但滞后)
# Q: 过程噪声协方差 (越大越信任动态变化)
KALMAN_R = 2.0
KALMAN_Q = 0.5