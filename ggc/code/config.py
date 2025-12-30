import os

# === 音频配置 ===
SAMPLE_RATE = 48000
DURATION = 0.1  # Chirp 持续时间
ANCHOR_F_START = 2000
ANCHOR_F_END = 4000
TARGET_F_START = 6000
TARGET_F_END = 8000

# 播放与录音设置
PLAY_GAIN = 0.8
RECORD_DURATION = 1.0  # 录音时长 (秒)
TARGET_WAIT_TIME = 0.5 # Target 收到信号后的延迟回复时间 (秒)
SPEED_OF_SOUND = 343.0

# === 网络配置 ===
PORT = 8888
# 命令字
CMD_READY = b'\x01'
CMD_DELTA = b'\x02'
CMD_FINAL_DIST = b'\x03'
CMD_SYNC_CALIB = b'\x04'
CMD_SYNC_TEST = b'\x05'

# === 校准与存储 ===
# 二次拟合模型: Dist_Corrected = A * (raw^2) + B * (raw) + C
# 默认值 (无修正): A=0, B=1, C=0
DEFAULT_A = 0.0
DEFAULT_B = 1.0
DEFAULT_C = 0.0

CALIBRATION_SAMPLES = 5
CALIBRATION_DIFF_THRESHOLD = 0.05 

DATA_DIR = "data"
RESULT_DIR = os.path.join(DATA_DIR, "results")
CALIBRATION_RAW_FILE = os.path.join(DATA_DIR, "calibration_raw.json")
CALIBRATION_FILE = os.path.join(DATA_DIR, "calibration_params.json")

if not os.path.exists(DATA_DIR):
    os.makedirs(DATA_DIR)