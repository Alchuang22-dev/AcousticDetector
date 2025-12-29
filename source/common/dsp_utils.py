# common/dsp_utils.py
import numpy as np
import scipy.signal as signal
import time
from .config import SystemConfig

class SignalFactory:
    @staticmethod
    def create_chirp(start_freq, end_freq, duration, fs=48000):
        t = np.linspace(0, duration, int(fs * duration))
        # SoundRuler 使用 Tukey 窗，边缘更平滑，能量更饱满
        try:
            w = signal.windows.tukey(len(t), alpha=0.2)
        except AttributeError:
            w = np.hanning(len(t))
            
        sig = signal.chirp(t, f0=start_freq, f1=end_freq, t1=duration, method='linear')
        sig = sig * w
        
        # 归一化并留出余量，防止生成时就削波
        sig = sig / np.max(np.abs(sig)) * 0.95
        
        return sig

    @staticmethod
    def create_tone(freq, duration, fs=48000):
        t = np.linspace(0, duration, int(fs * duration))
        return np.sin(2 * np.pi * freq * t)

class SignalProcessor:
    def __init__(self):
        self.cfg = SystemConfig
        nyquist = 0.5 * self.cfg.SAMPLE_RATE
        
        # 带通滤波器 (保留，用于滤除环境底噪)
        # Anchor: 1.5k-3.5k
        self.b_anc, self.a_anc = signal.butter(4, [(self.cfg.F_START-200)/nyquist, (self.cfg.F_END+200)/nyquist], btype='band')
        # Target: 4.5k-6.5k
        self.b_tgt, self.a_tgt = signal.butter(4, [(self.cfg.T_F_START-200)/nyquist, (self.cfg.T_F_END+200)/nyquist], btype='band')

    def generate_orthogonal_signals(self):
        """生成正交信号"""
        sig_anchor = SignalFactory.create_chirp(self.cfg.F_START, self.cfg.F_END, self.cfg.CHIRP_DURATION, self.cfg.SAMPLE_RATE)
        sig_target = SignalFactory.create_chirp(self.cfg.T_F_START, self.cfg.T_F_END, self.cfg.CHIRP_DURATION, self.cfg.SAMPLE_RATE)
        return sig_anchor, sig_target

    def generate_chirp(self):
        """兼容旧接口"""
        return SignalFactory.create_chirp(self.cfg.F_START, self.cfg.F_END, self.cfg.CHIRP_DURATION, self.cfg.SAMPLE_RATE)

    def apply_filter(self, data, mode='anchor'):
        if len(data) == 0: return data
        if mode == 'anchor':
            return signal.filtfilt(self.b_anc, self.a_anc, data)
        else:
            return signal.filtfilt(self.b_tgt, self.a_tgt, data)

    def calculate_correlation(self, recording, template):
        """
        用于可视化的互相关计算 (返回幅度)
        """
        if len(recording) == 0: return np.array([])
        # 简单归一化模板
        template = template - np.mean(template)
        template = template / (np.std(template) + 1e-10)
        
        corr = signal.correlate(recording, template, mode='valid')
        return np.abs(corr)

    def find_peak(self, recording, template, min_delay_sec=0.0):
        """
        [SoundRuler 核心算法复刻] 
        基于归一化互相关 (NCC) 的智能寻峰
        """
        if len(recording) == 0: return None, 0.0
        
        N = len(template)
        M = len(recording)
        if M < N: return None, 0.0

        # 1. 标准互相关 (Cross-Correlation)
        # mode='valid' 意味着只计算完全重叠的部分，输出长度 M - N + 1
        corr = signal.correlate(recording, template, mode='valid')
        
        # 2. 计算局部能量 (Local Energy)
        # 使用卷积加速计算 recording 中每个窗口的能量平方和
        recording_sq = recording ** 2
        window_ones = np.ones(N)
        local_energy_sq = signal.correlate(recording_sq, window_ones, mode='valid')
        
        # 开根号得到局部能量 (防止除零)
        local_energy = np.sqrt(local_energy_sq)
        local_energy = np.maximum(local_energy, 1e-10)
        
        # 3. 计算模板能量
        template_energy = np.sqrt(np.sum(template ** 2))
        
        # 4. 计算 NCC (归一化互相关)
        # NCC = Corr / (Local_Energy * Template_Energy)
        # 结果范围理论上在 [-1, 1] 之间
        ncc = corr / (local_energy * template_energy)
        abs_ncc = np.abs(ncc)
        
        # 5. 盲区处理
        min_samples = int(min_delay_sec * self.cfg.SAMPLE_RATE)
        if min_samples < len(abs_ncc):
            abs_ncc[:min_samples] = 0
            
        # 6. 寻峰 (基于相似度)
        # 阈值设为 0.3 (即 30% 相似度)，非常稳健
        peak_idx = np.argmax(abs_ncc)
        peak_val = abs_ncc[peak_idx]
        
        if peak_val < 0.05: return None, 0.0 # 相似度太低，可能是噪音
        
        # 7. 抛物线插值 (提升精度)
        i = int(peak_idx)
        if 0 < i < len(abs_ncc) - 1:
            y0 = abs_ncc[i - 1]
            y1 = abs_ncc[i]
            y2 = abs_ncc[i + 1]
            denom = 2 * (y0 - 2*y1 + y2)
            if denom != 0:
                delta = (y0 - y2) / denom
                peak_idx = peak_idx + delta

        return peak_idx, peak_val

    def sample_to_time(self, samples):
        return samples / self.cfg.SAMPLE_RATE

    def analyze_signal_quality(self, recording, fs=48000):
        if len(recording) == 0: return {}
        max_amp = np.max(np.abs(recording))
        n = len(recording)
        freqs = np.fft.rfftfreq(n, d=1/fs)
        mag = np.abs(np.fft.rfft(recording))
        norm_mag = mag / np.max(mag) if np.max(mag) > 0 else mag
        return {"max_amp": max_amp, "spectrum_mag": norm_mag, "freqs": freqs}

    def render_ascii_spectrum(self, q_report):
        if not q_report: return "No Data"
        return f"Peak: {q_report['max_amp']:.2f}"

# [Fix] 补全被误删的卡尔曼滤波器
class KalmanFilter:
    def __init__(self, R=5.0, Q=0.5, initial_value=0.0):
        """
        1D Kalman Filter (Constant Velocity Model)
        x = [position, velocity]^T
        R: 测量噪声 (数值越大越平滑，滞后越大)
        Q: 过程噪声 (数值越大反应越快，噪声越大)
        """
        self.x = np.array([[initial_value], [0.0]]) # State [pos, vel]
        self.P = np.eye(2) * 10.0 
        self.R = R 
        self.Q = np.eye(2) * Q 
        self.H = np.array([[1.0, 0.0]]) # 我们只能测量位置
        self.last_time = time.time()

    def filter(self, z):
        current_time = time.time()
        dt = current_time - self.last_time
        if dt <= 0: dt = 0.01
        self.last_time = current_time

        # 1. Prediction (预测)
        F = np.array([[1.0, dt], [0.0, 1.0]])
        self.x = F @ self.x
        self.P = F @ self.P @ F.T + self.Q

        # 2. Update (校正)
        y = z - self.H @ self.x 
        S = self.H @ self.P @ self.H.T + self.R
        K = self.P @ self.H.T @ np.linalg.inv(S) 
        
        self.x = self.x + K * y
        self.P = (np.eye(2) - K @ self.H) @ self.P
        
        return self.x[0, 0]