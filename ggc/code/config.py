# config.py
import os

# Audio Settings
SAMPLE_RATE = 48000
CHIRP_DURATION = 0.2
RECORD_DURATION = 3.0

# 频率设置 
ANCHOR_F_START = 2000
ANCHOR_F_END = 4000

TARGET_F_START = 6000
TARGET_F_END = 8000

# Timing
TARGET_WAIT_TIME = 0.5

# Network
PORT = 20000
SPEED_OF_SOUND = 343.0
PLAY_GAIN = 0.6

# 物理校准
DIST_AA = 0.0 
DIST_BB = 0.0

# 路径设置
RESULT_DIR = "results"
CALIBRATION_FILE = "calibration_data.json"       # 存放最终拟合参数 (Slope, Intercept)
CALIBRATION_RAW_FILE = "calibration_raw.json"    # 存放 (Real, Measured) 原始数据对

# 校准设置
CALIBRATION_SAMPLES = 5         # 每次校准采集次数
CALIBRATION_DIFF_THRESHOLD = 0.2 # 离群值阈值 (米): 如果某次测量值与中位数差距超过此值，则剔除

# 默认校准参数
DEFAULT_SLOPE = 1.0
DEFAULT_INTERCEPT = 0.0