import numpy as np
from scipy import signal
import json
import os
import time
import config

# ==========================================
# 1. 滤波器设计 (关键新增)
# ==========================================
def butter_bandpass(lowcut, highcut, fs, order=4):
    nyq = 0.5 * fs
    low = lowcut / nyq
    high = highcut / nyq
    b, a = signal.butter(order, [low, high], btype='band')
    return b, a

def apply_bandpass_filter(data, lowcut, highcut, fs=config.SAMPLE_RATE):
    """
    对信号进行带通滤波，大幅提升远距离下的信噪比。
    """
    if len(data) == 0: return data
    b, a = butter_bandpass(lowcut, highcut, fs, order=4)
    y = signal.filtfilt(b, a, data) # filtfilt 也就是零相位滤波，不会造成时间偏移
    return y

# ==========================================
# 2. 信号生成 (保持 Hanning)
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
# 3. 核心算法: 智能 NCC 寻峰
# ==========================================
def find_peak_ncc(recording, template, min_delay_sec=config.BLIND_ZONE_DURATION, sr=config.SAMPLE_RATE, f_range=None):
    """
    [增强版] 
    1. 带通滤波 (如果指定了 f_range)
    2. NCC 计算
    3. 基于 Prominence 的寻峰 (抗反射)
    """
    if len(recording) == 0: return 0.0
    
    # --- 步骤 A: 预处理 (带通滤波) ---
    # 这一步至关重要！如果 Chirp 是 6k-8k，那么 100Hz 的电流声或 15k 的风扇声都会被滤掉
    processed_rec = recording
    if f_range:
        # 稍微放宽一点频带，避免边缘衰减
        f_low = max(100, f_range[0] - 500)
        f_high = min(sr/2 - 100, f_range[1] + 500)
        processed_rec = apply_bandpass_filter(recording, f_low, f_high, sr)

    N = len(template)
    M = len(processed_rec)
    if M < N: return 0.0

    # --- 步骤 B: NCC 计算 ---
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
    # height: 最小高度 0.15 (确保是有效信号)
    # distance: 两个峰之间至少间隔 5ms (避免同一个波包内的抖动)
    # prominence: 峰的突起程度，能有效过滤噪声基底上的小毛刺
    peaks, properties = signal.find_peaks(abs_ncc, height=0.15, distance=int(sr*0.005), prominence=0.1)
    
    if len(peaks) == 0:
        # 降级策略：如果没有显著峰，找全局最大值
        global_max_idx = np.argmax(abs_ncc)
        if abs_ncc[global_max_idx] < 0.1: return 0.0 # 信号太弱
        peak_idx = float(global_max_idx)
    else:
        # [核心逻辑] 寻找“最早的有效峰”
        # 通常反射波会比直达波晚到，且幅度可能更大（叠加）。
        # 策略：找到最高峰，然后看它前面有没有幅度达到它 60% 的峰。如果有，前面的才是直达波。
        
        max_height = np.max(properties['peak_heights'])
        valid_threshold = max_height * 0.6 # 阈值系数
        
        # 筛选出所有高度合格的峰
        candidates = []
        for i in range(len(peaks)):
            if properties['peak_heights'][i] >= valid_threshold:
                candidates.append(peaks[i])
        
        # 取最早的一个 (index 最小的)
        peak_idx = float(candidates[0])

    # --- 步骤 D: 抛物线插值 (Sub-sample) ---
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

# ... (KalmanFilter, load_calibration_params, calculate_distance 等保持不变) ...
# 请确保把之前定义的 KalmanFilter 类保留在这里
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