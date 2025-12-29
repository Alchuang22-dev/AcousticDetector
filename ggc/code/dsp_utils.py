# dsp_utils.py
import numpy as np
from scipy import signal
import json
import os
import config

# 加载校准参数
def load_calibration_params():
    if os.path.exists(config.CALIBRATION_FILE):
        try:
            with open(config.CALIBRATION_FILE, 'r') as f:
                data = json.load(f)
                return data.get('slope', 1.0), data.get('intercept', 0.0)
        except:
            pass
    return config.DEFAULT_SLOPE, config.DEFAULT_INTERCEPT

# 全局变量存储参数，避免每次计算都读文件
CALIB_SLOPE, CALIB_INTERCEPT = load_calibration_params()

def generate_chirp(f_start, f_end, duration=config.CHIRP_DURATION, sr=config.SAMPLE_RATE):
    """生成线性调频信号，带汉宁窗以减少频谱泄露"""
    t = np.linspace(0, duration, int(sr * duration), endpoint=False)
    chirp_sig = signal.chirp(t, f0=f_start, f1=f_end, t1=duration, method='linear')
    window = np.hanning(len(chirp_sig))
    return chirp_sig * window

def prepare_playback_signal(chirp_signal, total_duration, delay_time=0.0, sr=config.SAMPLE_RATE):
    """构建用于 sd.playrec 的全长信号数组"""
    total_samples = int(total_duration * sr)
    start_idx = int(delay_time * sr)
    
    out_signal = np.zeros(total_samples, dtype=np.float32)
    chirp_len = len(chirp_signal)
    end_idx = start_idx + chirp_len
    
    if end_idx <= total_samples:
        out_signal[start_idx:end_idx] = chirp_signal
    else:
        valid_len = total_samples - start_idx
        out_signal[start_idx:] = chirp_signal[:valid_len]
        
    return out_signal

def find_signal_start_time(audio_signal, template_chirp, sr=config.SAMPLE_RATE):
    """使用互相关查找信号峰值时间"""
    correlation = signal.correlate(audio_signal, template_chirp, mode='valid')
    abs_corr = np.abs(correlation)
    peak_idx = np.argmax(abs_corr)
    return peak_idx / sr

def calculate_distance(delta_anchor, delta_target):
    """BeepBeep 协议距离计算公式，并应用线性校准"""
    # 1. 原始物理计算
    t_round_trip = delta_anchor - delta_target
    raw_dist = (config.SPEED_OF_SOUND / 2.0) * t_round_trip
    raw_dist -= (config.DIST_AA + config.DIST_BB)
    
    # 2. 应用拟合校准 (Real = a * Measured + b)
    # 注意：这个函数是在 Anchor 端调用的，所以 Anchor 端目录下必须有 calibration_data.json
    # 或者手动修改 config.py 里的 DEFAULT 参数
    final_dist = CALIB_SLOPE * raw_dist + CALIB_INTERCEPT
    
    return final_dist