# common/config.py

class SystemConfig:
    # ... 其他参数保持不变 ...
    SAMPLE_RATE = 48000
    SOUND_SPEED = 34300.0
    
    # 恢复 0.1s 以保证能量
    CHIRP_DURATION = 0.1     
    
    # --- 频率调整 ---
    # Anchor: 1.5k - 3.5k (避开工频和低频噪声)
    F_START = 1500            
    F_END = 3500
    
    # Target: 4.5k - 6.5k (下移 1.5kHz，避开高频衰减区)
    T_F_START = 4500
    T_F_END = 6500
    
    # --- 测距参数 ---
    # 录音窗口稍微加长一点点以适应 0.1s 的 chirp
    REC_DURATION = 0.3        
    
    TARGET_DELAY = 0.1       
    
    DEFAULT_PORT = 8888
    DISTANCE_OFFSET_CM = 0.0