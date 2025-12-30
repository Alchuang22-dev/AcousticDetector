# dsp_utils.py
import numpy as np
from scipy import signal
import sounddevice as sd
import json
import os
import time
import config

# ==========================================
# 1. 硬件探测与初始化
# ==========================================
def get_device_capabilities():
    """
    [新增] 获取当前音频设备的真实能力，排除设备自身干扰。
    返回: (input_channels, default_samplerate)
    """
    try:
        # 获取默认输入设备信息
        device_info = sd.query_devices(kind='input')
        channels = device_info.get('max_input_channels', 1)
        rate = device_info.get('default_samplerate', 48000)
        print(f"[Hardware] Detected Input: {device_info['name']}, Chans: {channels}, Rate: {rate}")
        return int(channels), int(rate)
    except Exception as e:
        print(f"[Hardware] Detection failed: {e}")
        return 1, 48000

def warmup_audio():
    try:
        silent = np.zeros(int(config.SAMPLE_RATE * 0.1), dtype=np.float32)
        sd.play(silent, samplerate=config.SAMPLE_RATE, blocking=True)
    except Exception as e:
        print(f"Audio warmup warning: {e}")

# ==========================================
# 2. 信号生成 (Hanning 窗优化)
# ==========================================
def generate_chirp(f_start, f_end, duration=config.CHIRP_DURATION, sr=config.SAMPLE_RATE):
    t = np.linspace(0, duration, int(sr * duration), endpoint=False)
    # [优化] 使用 Hanning 窗，旁瓣抑制比 Tukey 窗更好 (-31dB)
    # 这对解决近场“假峰”至关重要
    w = np.hanning(len(t))
    
    sig = signal.chirp(t, f0=f_start, f1=f_end, t1=duration, method='linear')
    sig = sig * w
    
    # 归一化，留一点余量防止DAC削波
    max_val = np.max(np.abs(sig))
    if max_val > 0:
        sig = sig / max_val * 0.95
        
    return sig

def prepare_playback_signal(chirp_signal, total_duration, delay_time=0.0, sr=config.SAMPLE_RATE):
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

# ==========================================
# 3. 核心算法: NCC 寻峰 & 卡尔曼滤波
# ==========================================

class KalmanFilter:
    def __init__(self, R=config.KALMAN_R, Q=config.KALMAN_Q, initial_value=0.0):
        """
        简单的一维卡尔曼滤波器，用于平滑距离测量值。
        """
        # 状态向量 [位置, 速度]
        self.x = np.array([[initial_value], [0.0]])
        self.P = np.eye(2) * 10.0 
        self.R = R 
        self.Q = np.eye(2) * Q 
        self.H = np.array([[1.0, 0.0]]) # 测量矩阵
        self.last_time = time.time()

    def filter(self, z):
        current_time = time.time()
        dt = current_time - self.last_time
        if dt <= 0: dt = 0.01
        self.last_time = current_time
        
        # Predict
        F = np.array([[1.0, dt], [0.0, 1.0]])
        self.x = F @ self.x
        self.P = F @ self.P @ F.T + self.Q
        
        # Update
        y = z - self.H @ self.x 
        S = self.H @ self.P @ self.H.T + self.R
        K = self.P @ self.H.T @ np.linalg.inv(S) 
        
        self.x = self.x + K * y
        self.P = (np.eye(2) - K @ self.H) @ self.P
        
        return self.x[0, 0]

def find_peak_ncc(recording, template, min_delay_sec=config.BLIND_ZONE_DURATION, sr=config.SAMPLE_RATE):
    """
    [核心算法] 基于 NCC (归一化互相关) 的寻峰
    相比 GCC-PHAT，NCC 在低信噪比下更稳定，不易产生随机跳变。
    包含：
    1. 局部能量归一化
    2. 近场盲区屏蔽
    3. 抛物线插值 (Sub-sample accuracy)
    """
    if len(recording) == 0: return 0.0
    
    N = len(template)
    M = len(recording)
    if M < N: return 0.0

    # 1. 标准互相关 (Valid模式)
    corr = signal.correlate(recording, template, mode='valid')
    
    # 2. 计算局部能量 (用于归一化) - 快速算法
    # NCC = CrossCorr / (sqrt(Energy_Rec) * sqrt(Energy_Template))
    recording_sq = recording ** 2
    window_ones = np.ones(N)
    local_energy_sq = signal.correlate(recording_sq, window_ones, mode='valid')
    local_energy = np.sqrt(np.maximum(local_energy_sq, 1e-10))
    template_energy = np.sqrt(np.sum(template ** 2))
    
    # 3. NCC 计算
    ncc = corr / (local_energy * template_energy + 1e-10)
    abs_ncc = np.abs(ncc)
    
    # 4. [关键优化] 近场盲区处理
    # 强制将 min_delay_sec 之前的相关值置零，防止自身发射的串扰
    min_samples = int(min_delay_sec * sr)
    if min_samples < len(abs_ncc):
        abs_ncc[:min_samples] = 0
        
    # 5. 寻峰策略
    global_max_idx = np.argmax(abs_ncc)
    global_max_val = abs_ncc[global_max_idx]
    
    # 阈值判定 (NCC 值域 0-1)，过低则认为信号丢失
    if global_max_val < 0.1: return 0.0

    peak_idx = float(global_max_idx)
    
    # 6. 抛物线插值 (提升精度到采样点之间)
    # 利用峰值左右两点拟合抛物线顶点
    i = int(global_max_idx)
    if 0 < i < len(abs_ncc) - 1:
        y0 = abs_ncc[i - 1]
        y1 = abs_ncc[i]
        y2 = abs_ncc[i + 1]
        denom = 2 * (y0 - 2*y1 + y2)
        if denom != 0:
            delta = (y0 - y2) / denom
            # 限制 delta 在 +/- 1 之间，防止数值不稳定
            if -1.0 <= delta <= 1.0:
                peak_idx = peak_idx + delta

    return peak_idx / sr

# ==========================================
# 4. 校准与计算
# ==========================================

# 加载校准参数
def load_calibration_params():
    if os.path.exists(config.CALIBRATION_FILE):
        try:
            with open(config.CALIBRATION_FILE, 'r') as f:
                data = json.load(f)
                return (data.get('coeff_a', config.DEFAULT_COEFF_A),
                        data.get('coeff_b', config.DEFAULT_COEFF_B),
                        data.get('coeff_c', config.DEFAULT_COEFF_C))
        except:
            pass
    return config.DEFAULT_COEFF_A, config.DEFAULT_COEFF_B, config.DEFAULT_COEFF_C

CALIB_A, CALIB_B, CALIB_C = load_calibration_params()

def reload_calibration():
    global CALIB_A, CALIB_B, CALIB_C
    CALIB_A, CALIB_B, CALIB_C = load_calibration_params()

def is_calibration_default():
    """判断当前是否为默认校准参数"""
    return (CALIB_A == config.DEFAULT_COEFF_A and 
            CALIB_B == config.DEFAULT_COEFF_B and 
            CALIB_C == config.DEFAULT_COEFF_C)

def calculate_distance(delta_anchor, delta_target, use_calibration=True):
    # 1. 原始物理计算
    t_round_trip = delta_anchor - delta_target
    raw_dist = (config.SPEED_OF_SOUND / 2.0) * t_round_trip
    raw_dist -= (config.DIST_AA + config.DIST_BB)
    
    if not use_calibration:
        return raw_dist
    
    # 2. 应用二次拟合校准
    final_dist = (CALIB_A * (raw_dist ** 2)) + (CALIB_B * raw_dist) + CALIB_C
    return final_dist