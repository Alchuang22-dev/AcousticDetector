# dsp_utils.py
import numpy as np
from scipy import signal
import json
import os
import time
import config

# ==========================================
# 1. 滤波器设计 (新增)
# ==========================================
def butter_bandpass(lowcut, highcut, fs, order=4):
    nyq = 0.5 * fs
    low = lowcut / nyq
    high = highcut / nyq
    # 确保频率在有效范围内
    low = max(0.001, low)
    high = min(0.999, high)
    b, a = signal.butter(order, [low, high], btype='band')
    return b, a

def apply_bandpass_filter(data, lowcut, highcut, fs=config.SAMPLE_RATE):
    """
    对信号进行带通滤波，大幅提升远距离下的信噪比。
    """
    if len(data) == 0: return data
    try:
        b, a = butter_bandpass(lowcut, highcut, fs, order=4)
        # axis=0 确保对列向量(如果有)正确操作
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
# 3. 核心算法: 智能 NCC 寻峰 (已更新)
# ==========================================
def find_peak_ncc(recording, template, min_delay_sec=config.BLIND_ZONE_DURATION, sr=config.SAMPLE_RATE, f_range=None):
    """
    [增强版] 
    1. 带通滤波 (如果指定了 f_range)
    2. NCC 计算
    3. 基于 Prominence 的寻峰 (抗反射)
    
    参数 f_range: tuple (low_freq, high_freq) 或 None
    """
    if len(recording) == 0: return 0.0
    
    # --- 步骤 A: 预处理 (带通滤波) ---
    processed_rec = recording.copy()
    
    # 将输入转为一维数组，防止 shape=(N,1) 导致后续计算维度不对
    if processed_rec.ndim > 1:
        processed_rec = processed_rec.flatten()
    
    if f_range:
        # 稍微放宽一点频带，避免边缘衰减
        f_low = max(100, f_range[0] - 500)
        f_high = min(sr/2 - 100, f_range[1] + 500)
        processed_rec = apply_bandpass_filter(processed_rec, f_low, f_high, sr)

    N = len(template)
    M = len(processed_rec)
    if M < N: return 0.0

    # --- 步骤 B: NCC 计算 ---
    # mode='valid' 意味着只计算完全重叠的部分
    corr = signal.correlate(processed_rec, template, mode='valid')
    
    # 能量归一化
    rec_sq = processed_rec ** 2
    window_ones = np.ones(N)
    local_energy_sq = signal.correlate(rec_sq, window_ones, mode='valid')
    local_energy = np.sqrt(np.maximum(local_energy_sq, 1e-10))
    template_energy = np.sqrt(np.sum(template ** 2))
    
    ncc = corr / (local_energy * template_energy + 1e-10)
    abs_ncc = np.abs(ncc)
    
    # 盲区处理
    min_samples = int(min_delay_sec * sr)
    if min_samples < len(abs_ncc):
        abs_ncc[:min_samples] = 0

    # --- 步骤 C: 智能寻峰 (抗反射) ---
    # 寻找所有显著的峰值
    # height: 最小相关性 0.15 (太低说明根本没对上)
    # distance: 两个峰之间至少间隔 5ms
    # prominence: 峰的突起程度，能有效过滤噪声
    peaks, properties = signal.find_peaks(abs_ncc, height=0.15, distance=int(sr*0.005), prominence=0.1)
    
    peak_idx = 0.0
    
    if len(peaks) == 0:
        # 降级策略：如果没有显著峰，找全局最大值
        global_max_idx = np.argmax(abs_ncc)
        # 如果连全局最大值都非常小，说明可能没收到信号
        if abs_ncc[global_max_idx] < 0.1: 
            return 0.0 
        peak_idx = float(global_max_idx)
    else:
        # [核心逻辑] 寻找“最早的有效峰”
        # 很多时候，反射波幅度比直达波还大。
        # 策略：找到最高峰，然后看它前面有没有幅度达到它 60% 的峰。
        # 如果有，前面的通常是直达波。
        
        max_height = np.max(properties['peak_heights'])
        valid_threshold = max_height * 0.6 # 阈值系数
        
        # 筛选出所有高度合格的峰
        candidates = []
        for i in range(len(peaks)):
            if properties['peak_heights'][i] >= valid_threshold:
                candidates.append(peaks[i])
        
        # 取最早的一个 (index 最小的)
        if len(candidates) > 0:
            peak_idx = float(candidates[0])
        else:
            peak_idx = float(peaks[0])

    # --- 步骤 D: 抛物线插值 (Sub-sample accuracy) ---
    i = int(peak_idx)
    if 0 < i < len(abs_ncc) - 1:
        y0 = abs_ncc[i - 1]
        y1 = abs_ncc[i]
        y2 = abs_ncc[i + 1]
        denom = 2 * (y0 - 2*y1 + y2)
        if denom != 0:
            delta = (y0 - y2) / denom
            # 限制 delta 在 [-1, 1] 之间，防止异常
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
    # 基础公式: d = c * (dt_target - dt_anchor) / 2
    raw_time_diff = (delta_target - delta_anchor) / 2.0
    dist = config.SPEED_OF_SOUND * raw_time_diff
    
    if not use_calibration or len(_calibration_data) < 2:
        return dist

    # 线性回归校准 y = kx + b
    # x: measured (dist), y: real
    reals = np.array([p['real'] for p in _calibration_data])
    meas = np.array([p['measured'] for p in _calibration_data])
    
    A = np.vstack([meas, np.ones(len(meas))]).T
    k, b = np.linalg.lstsq(A, reals, rcond=None)[0]
    
    calibrated_dist = k * dist + b
    return calibrated_dist