# dsp_utils.py
import numpy as np
from scipy import signal
import config

def generate_chirp(f_start, f_end, duration=config.CHIRP_DURATION, sr=config.SAMPLE_RATE):
    """生成线性调频信号，带汉宁窗以减少频谱泄露"""
    t = np.linspace(0, duration, int(sr * duration), endpoint=False)
    chirp_sig = signal.chirp(t, f0=f_start, f1=f_end, t1=duration, method='linear')
    window = np.hanning(len(chirp_sig))
    return chirp_sig * window

def prepare_playback_signal(chirp_signal, total_duration, delay_time=0.0, sr=config.SAMPLE_RATE):
    """
    构建用于 sd.playrec 的全长信号数组。
    Anchor: delay_time = 0 (立即播放)
    Target: delay_time = TARGET_WAIT_TIME (先静音，再播放)
    """
    total_samples = int(total_duration * sr)
    start_idx = int(delay_time * sr)
    
    # 创建全零数组 (静音)
    out_signal = np.zeros(total_samples, dtype=np.float32)
    
    # 将 chirp 填入指定位置
    chirp_len = len(chirp_signal)
    end_idx = start_idx + chirp_len
    
    if end_idx <= total_samples:
        out_signal[start_idx:end_idx] = chirp_signal
    else:
        # 如果超出录音时长，截断
        valid_len = total_samples - start_idx
        out_signal[start_idx:] = chirp_signal[:valid_len]
        
    return out_signal

def find_signal_start_time(audio_signal, template_chirp, sr=config.SAMPLE_RATE):
    """使用互相关查找信号峰值时间"""
    # mode='valid' 速度最快，但要求 audio > template
    correlation = signal.correlate(audio_signal, template_chirp, mode='valid')
    abs_corr = np.abs(correlation)
    peak_idx = np.argmax(abs_corr)
    # 峰值索引对应的就是信号在录音中的起始时刻
    return peak_idx / sr

def calculate_distance(delta_anchor, delta_target):
    """BeepBeep 协议距离计算公式"""
    t_round_trip = delta_anchor - delta_target
    dist = (config.SPEED_OF_SOUND / 2.0) * t_round_trip
    # 减去设备内部偏差 (物理校准)
    dist -= (config.DIST_AA + config.DIST_BB)
    return dist