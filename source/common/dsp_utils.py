# common/dsp_utils.py
import numpy as np
import scipy.signal as signal
from .config import SystemConfig

class SignalFactory:
    @staticmethod
    def create_chirp(start_freq, end_freq, duration, fs=48000):
        t = np.linspace(0, duration, int(fs * duration))
        w = signal.windows.tukey(len(t), alpha=0.2)
        sig = signal.chirp(t, f0=start_freq, f1=end_freq, t1=duration, method='linear')
        return sig * w

class SignalProcessor:
    def __init__(self):
        self.cfg = SystemConfig
        nyquist = 0.5 * self.cfg.SAMPLE_RATE
        # 更新滤波器以匹配新频段 (留 200Hz 裕量)
        # Anchor: 1.5k-3.5k -> Filter: 1.3k-3.7k
        self.b_anc, self.a_anc = signal.butter(4, [(self.cfg.F_START-200)/nyquist, (self.cfg.F_END+200)/nyquist], btype='band')
        # Target: 4.5k-6.5k -> Filter: 4.3k-6.7k
        self.b_tgt, self.a_tgt = signal.butter(4, [(self.cfg.T_F_START-200)/nyquist, (self.cfg.T_F_END+200)/nyquist], btype='band')

    def generate_orthogonal_signals(self):
        sig_anchor = SignalFactory.create_chirp(self.cfg.F_START, self.cfg.F_END, self.cfg.CHIRP_DURATION, self.cfg.SAMPLE_RATE)
        sig_target = SignalFactory.create_chirp(self.cfg.T_F_START, self.cfg.T_F_END, self.cfg.CHIRP_DURATION, self.cfg.SAMPLE_RATE)
        return sig_anchor, sig_target

    def generate_chirp(self):
        return SignalFactory.create_chirp(self.cfg.F_START, self.cfg.F_END, self.cfg.CHIRP_DURATION, self.cfg.SAMPLE_RATE)

    def apply_filter(self, data, mode='anchor'):
        if len(data) == 0: return data
        if mode == 'anchor':
            return signal.filtfilt(self.b_anc, self.a_anc, data)
        else:
            return signal.filtfilt(self.b_tgt, self.a_tgt, data)

    def calculate_correlation(self, recording, template):
        if len(recording) == 0: return np.array([])
        template = template - np.mean(template)
        std_temp = np.std(template)
        if std_temp > 0: template = template / std_temp
            
        corr = signal.correlate(recording, template, mode='full')
        lag_correction = len(template) - 1
        valid_corr = corr[lag_correction:] if len(corr) > lag_correction else corr
        if len(valid_corr) > len(recording): valid_corr = valid_corr[:len(recording)]
            
        return np.abs(valid_corr)

    def find_peak(self, recording, template, min_delay_sec=0.0):
        """
        [Fix] 返回 (idx, amp) 且移除硬编码阈值
        """
        if len(recording) == 0: return None, 0.0
        
        # 1. 互相关
        corr = signal.correlate(recording, template, mode='valid')
        abs_corr = np.abs(corr)
        
        # 2. 盲区
        min_samples = int(min_delay_sec * self.cfg.SAMPLE_RATE)
        if min_samples < len(abs_corr):
            abs_corr[:min_samples] = 0
            
        # 3. 找峰值
        peak_idx = np.argmax(abs_corr)
        peak_val = abs_corr[peak_idx]
        
        # 不再在这里判断 < 0.1，交由 Logic 层决定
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
        return {
            "max_amp": max_amp,
            "spectrum_mag": norm_mag,
            "freqs": freqs
        }