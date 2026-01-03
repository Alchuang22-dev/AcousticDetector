# dsp_utils.py
import numpy as np
from scipy import signal
import json
import os
import time
import config

# ==========================================
# 1. 滤波器设计
# ==========================================
def butter_bandpass(lowcut, highcut, fs, order=4):
    nyq = 0.5 * fs
    low = lowcut / nyq
    high = highcut / nyq
    low = max(0.001, low)
    high = min(0.999, high)
    b, a = signal.butter(order, [low, high], btype='band')
    return b, a

def apply_bandpass_filter(data, lowcut, highcut, fs=config.SAMPLE_RATE):
    if len(data) == 0: return data
    try:
        b, a = butter_bandpass(lowcut, highcut, fs, order=4)
        y = signal.filtfilt(b, a, data, axis=0) 
        return y
    except Exception as e:
        print(f"[Filter Error] {e}")
        return data

# ==========================================
# 2. 信号生成
# ==========================================
def generate_chirp(f_start, f_end, duration=config.CHIRP_DURATION, sr=config.SAMPLE_RATE):
    t = np.linspace(0, duration, int(sr * duration), endpoint=False)
    w = np.hanning(len(t))
    sig = signal.chirp(t, f0=f_start, f1=f_end, t1=duration, method='linear')
    sig = sig * w
    max_val = np.max(np.abs(sig))
    if max_val > 0:
        sig = sig / max_val * 0.95
    return sig

# ==========================================
# 3. 核心算法: 智能 NCC 寻峰 (针对远距离和障碍物优化)
# ==========================================
def find_peak_ncc(recording, template, min_delay_sec=config.BLIND_ZONE_DURATION, sr=config.SAMPLE_RATE, f_range=None):
    """
    [重构版] 
    1. 带通滤波
    2. NCC 计算
    3. 动态噪声基底计算 (CFAR风格)
    4. 首径检测 (First Peak Detection) - 解决障碍物反射问题
    """
    if len(recording) == 0: return 0.0
    
    # --- A. 预处理 ---
    processed_rec = recording.copy()
    if processed_rec.ndim > 1:
        processed_rec = processed_rec.flatten()
    
    if f_range:
        f_low = max(100, f_range[0] - 500)
        f_high = min(sr/2 - 100, f_range[1] + 500)
        processed_rec = apply_bandpass_filter(processed_rec, f_low, f_high, sr)

    N = len(template)
    M = len(processed_rec)
    if M < N: return 0.0

    # --- B. NCC 计算 ---
    corr = signal.correlate(processed_rec, template, mode='valid')
    
    # 能量归一化
    rec_sq = processed_rec ** 2
    window_ones = np.ones(N)
    local_energy_sq = signal.correlate(rec_sq, window_ones, mode='valid')
    local_energy = np.sqrt(np.maximum(local_energy_sq, 1e-10))
    template_energy = np.sqrt(np.sum(template ** 2))
    
    ncc = corr / (local_energy * template_energy + 1e-10)
    abs_ncc = np.abs(ncc)
    
    # 盲区清零
    min_samples = int(min_delay_sec * sr)
    if min_samples < len(abs_ncc):
        abs_ncc[:min_samples] = 0

    # --- C. 动态阈值与首径检测 (关键修改) ---
    
    # 1. 计算噪声基底 (Noise Floor)
    # 取绝对值的均值和标准差
    noise_mean = np.mean(abs_ncc)
    noise_std = np.std(abs_ncc)
    
    # 2. 设定动态阈值
    # 规则：必须高于 (均值 + 4倍标准差)，且绝对值至少为 0.08 (防止纯噪声环境误判)
    # 之前的 0.15 对于 7m 来说太高了，0.08 配合 4*std 更安全
    dynamic_threshold = noise_mean + 4.0 * noise_std
    final_threshold = max(dynamic_threshold, 0.08)
    
    # 3. 寻找峰值
    # prominence: 突起度，确保它是一个独立的峰，而不是大峰旁边的抖动
    peaks, properties = signal.find_peaks(abs_ncc, height=final_threshold, distance=int(sr*0.001), prominence=0.05)
    
    peak_idx = 0.0
    
    if len(peaks) == 0:
        # 降级：如果找不到显著峰，尝试找全局最大值，但要求至少有一点相关性
        global_max_idx = np.argmax(abs_ncc)
        if abs_ncc[global_max_idx] > 0.06: 
            peak_idx = float(global_max_idx)
        else:
            return 0.0 # 信号丢失
    else:
        # [核心逻辑] 首径检测 (First Arrival Path)
        # 在所有超过阈值的峰中，选择时间最早的那个。
        # 物理意义：直达波路径最短，一定最先到达。反射波路径长，后到达。
        # 即使直达波被障碍物衰减得很弱，只要它超过了 final_threshold，我们就选它。
        
        # 按照索引(时间)排序，取第一个
        sorted_peaks = np.sort(peaks)
        peak_idx = float(sorted_peaks[0])

    # --- D. 抛物线插值 (Sub-sample accuracy) ---
    i = int(peak_idx)
    if 0 < i < len(abs_ncc) - 1:
        y0 = abs_ncc[i - 1]
        y1 = abs_ncc[i]
        y2 = abs_ncc[i + 1]
        denom = 2 * (y0 - 2*y1 + y2)
        if denom != 0:
            delta = (y0 - y2) / denom
            if -1.0 <= delta <= 1.0:
                peak_idx = peak_idx + delta

    return peak_idx / sr

# ==========================================
# 4. 卡尔曼滤波与距离计算
# ==========================================
class KalmanFilter:
    def __init__(self, R=config.KALMAN_R, Q=config.KALMAN_Q, initial_value=0.0):
        self.x = np.array([[initial_value], [0.0]])
        self.P = np.eye(2) * 10.0 
        self.R = R 
        self.Q = np.eye(2) * Q 
        self.H = np.array([[1.0, 0.0]])
        self.last_time = time.time()

    def filter(self, z):
        current_time = time.time()
        dt = current_time - self.last_time
        if dt <= 0: dt = 0.01
        self.last_time = current_time
        F = np.array([[1.0, dt], [0.0, 1.0]])
        self.x = F @ self.x
        self.P = F @ self.P @ F.T + self.Q
        y = z - self.H @ self.x 
        S = self.H @ self.P @ self.H.T + self.R
        K = self.P @ self.H.T @ np.linalg.inv(S) 
        self.x = self.x + K * y
        self.P = (np.eye(2) - K @ self.H) @ self.P
        return self.x[0, 0]

# 全局变量缓存校准数据
_calibration_data = []

def reload_calibration():
    global _calibration_data
    _calibration_data = []
    if os.path.exists(config.CALIBRATION_RAW_FILE):
        try:
            with open(config.CALIBRATION_RAW_FILE, 'r') as f:
                _calibration_data = json.load(f)
        except: pass

def is_calibration_default():
    return len(_calibration_data) < 2

def calculate_distance(delta_anchor, delta_target, use_calibration=True):
    # 基础公式: d = c * (dt_anchor - dt_target) / 2
    raw_time_diff = (delta_anchor - delta_target) / 2.0
    dist = config.SPEED_OF_SOUND * raw_time_diff
    
    if not use_calibration or len(_calibration_data) < 2:
        return dist

    # 线性回归校准 y = kx + b
    reals = np.array([p['real'] for p in _calibration_data])
    meas = np.array([p['measured'] for p in _calibration_data])
    
    A = np.vstack([meas, np.ones(len(meas))]).T
    k, b = np.linalg.lstsq(A, reals, rcond=None)[0]
    
    calibrated_dist = k * dist + b
    return calibrated_dist