# common/config.py

class SystemConfig:
    # --- 声学参数 ---
    SAMPLE_RATE = 48000       # 采样率 (Hz)
    SOUND_SPEED = 34300.0     # 声速 (cm/s), 可根据温度校准
    
    # --- 信号参数 ---
    CHIRP_DURATION = 0.02     # Chirp 信号时长 (s)
    F_START = 2000            # Chirp 起始频率 (Hz)
    F_END = 6000              # Chirp 终止频率 (Hz)
    
    # --- 测距参数 ---
    REC_DURATION = 0.15       # 单次测量录音时长 (s)
    TARGET_DELAY = 0.05        # Target 端后发声的延迟 (s)
    
    # --- 网络参数 ---
    DEFAULT_PORT = 8888
    
    # --- 预留给 Beacon/高精度调制的配置 ---
    # 未来可以在这里扩展 BPSK_CARRIER_FREQ 等参数