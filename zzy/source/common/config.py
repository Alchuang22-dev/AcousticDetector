# common/config.py

class SystemConfig:
    # 基础声学参数
    SAMPLE_RATE = 48000
    SOUND_SPEED = 34300.0  # cm/s
    
    # 信号时长 (0.1s 保证能量)
    CHIRP_DURATION = 0.1   
    
    # --- 频率物理隔离 ---
    # Anchor: 1.5k - 3.5k (避开工频和低频噪声)
    F_START = 1500.0
    F_END = 3500.0
    
    # Target: 4.5k - 6.5k (下移 1.5kHz，避开高频衰减区)
    T_F_START = 4500.0
    T_F_END = 6500.0
    
    # --- 测距时序参数 ---
    # 给声卡留出 300ms 启动时间，兼顾稳定性和刷新率
    # 如果电脑性能极好，未来可尝试挑战 0.2
    TARGET_DELAY = 0.2     
    
    # 默认录音时长 (会被动态逻辑覆盖，但保留作为安全底线)
    REC_DURATION = 0.5     
    
    # 网络参数
    DEFAULT_PORT = 8888
    
    # 距离校准 (相信算法自动抵消)
    DISTANCE_OFFSET_CM = 0.0