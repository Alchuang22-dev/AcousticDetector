# common/dsp_utils.py
import numpy as np
import scipy.signal as signal
from .config import SystemConfig

class SignalFactory:
    """信号工厂：负责生成正交 Chirp 和 Tone 信号"""
    
    @staticmethod
    def create_chirp(start_freq, end_freq, duration, fs=48000):
        t = np.linspace(0, duration, int(fs * duration))
        
        # [改进] 使用 Tukey 窗 (alpha=0.1)
        # 相比 Hanning 窗，Tukey 窗顶部是平的，能保留更多信号能量，同时消除边缘咔哒声
        try:
            w = signal.windows.tukey(len(t), alpha=0.1)
        except AttributeError:
            # 如果 scipy 版本过老不支持 windows.tukey，回退到 hanning
            w = np.hanning(len(t))
            
        sig = signal.chirp(t, f0=start_freq, f1=end_freq, t1=duration, method='linear')
        return sig * w

    @staticmethod
    def create_tone(freq, duration, fs=48000):
        t = np.linspace(0, duration, int(fs * duration))
        return np.sin(2 * np.pi * freq * t)

class SignalProcessor:
    def __init__(self):
        self.cfg = SystemConfig
        
        # === [新增] 初始化带通滤波器 ===
        # 目的：滤除 161Hz 削波噪声和工频干扰，只保留 Chirp 频段
        nyquist = 0.5 * self.cfg.SAMPLE_RATE
        
        # 留出 500Hz 的余量，防止切断 Chirp 边缘
        low = (self.cfg.F_START - 500) / nyquist
        high = (self.cfg.F_END + 500) / nyquist
        
        # 边界安全检查
        low = max(0.01, low)
        high = min(0.99, high)
        
        # 4阶巴特沃斯带通滤波器
        self.b, self.a = signal.butter(4, [low, high], btype='band')

    def generate_orthogonal_signals(self):
        """生成正交信号：Anchor(Up), Target(Down)"""
        sig_anchor = SignalFactory.create_chirp(self.cfg.F_START, self.cfg.F_END, self.cfg.CHIRP_DURATION, self.cfg.SAMPLE_RATE)
        sig_target = SignalFactory.create_chirp(self.cfg.F_END, self.cfg.F_START, self.cfg.CHIRP_DURATION, self.cfg.SAMPLE_RATE)
        return sig_anchor, sig_target

    def generate_chirp(self):
        return SignalFactory.create_chirp(self.cfg.F_START, self.cfg.F_END, self.cfg.CHIRP_DURATION, self.cfg.SAMPLE_RATE)

    def apply_filter(self, data):
        """
        [核心功能] 应用带通滤波
        使用 filtfilt 实现零相位滤波（不会导致信号在时间轴上偏移）
        """
        if len(data) == 0: return data
        try:
            return signal.filtfilt(self.b, self.a, data)
        except Exception as e:
            print(f"Filter error: {e}")
            return data

    def calculate_correlation(self, recording, template):
        """
        [改进] 计算互相关 (Match Filter)
        增加归一化和去直流，提高抗干扰能力
        """
        if len(recording) == 0: return np.array([])
        
        # 1. 模板归一化 (去除幅度影响，只看波形相似度)
        template = template - np.mean(template)
        std_temp = np.std(template)
        if std_temp > 0:
            template = template / std_temp
        
        # 2. 录音片段去直流 (可选，视滤波器效果而定，加上更保险)
        # recording = recording - np.mean(recording) 
        
        # 3. 核心互相关
        corr = signal.correlate(recording, template, mode='full')
        
        # 4. [关键] 对齐处理
        # correlated 的结果长度是 N+M-1，峰值会滞后 (len(template)-1)
        # 我们需要截取掉前面的滞后部分，使 index 0 对应 recording 的起始点
        lag_correction = len(template) - 1
        
        if len(corr) > lag_correction:
            valid_corr = corr[lag_correction:]
        else:
            valid_corr = corr
            
        # 截断到 recording 的长度，保证时间轴对齐
        if len(valid_corr) > len(recording):
            valid_corr = valid_corr[:len(recording)]
            
        return np.abs(valid_corr)

    def sample_to_time(self, samples):
        return samples / self.cfg.SAMPLE_RATE

    def analyze_signal_quality(self, recording, fs=48000):
        """分析信号质量 (支持传入滤波后的信号)"""
        if len(recording) == 0: return {}
        
        max_amp = np.max(np.abs(recording))
        is_clipped = max_amp > 0.98
        
        # 频谱分析
        n = len(recording)
        freqs = np.fft.rfftfreq(n, d=1/fs)
        mag = np.abs(np.fft.rfft(recording))
        
        # 归一化幅度以便观察
        norm_mag = mag / np.max(mag) if np.max(mag) > 0 else mag
        
        # 找峰值频率
        peak_idx = np.argmax(mag)
        peak_freq = freqs[peak_idx]
        
        # 简单 SNR 计算 (峰值 / 中位数底噪)
        noise_floor = np.median(mag)
        snr = 20 * np.log10(np.max(mag) / noise_floor) if noise_floor > 0 else 0
        
        return {
            "max_amp": max_amp,
            "is_clipped": is_clipped,
            "peak_freq": peak_freq,
            "snr": snr,
            "spectrum_mag": norm_mag,
            "freqs": freqs
        }

    def render_ascii_spectrum(self, q_report):
        """绘制频谱图"""
        if not q_report: return "No Data"
        freqs = q_report['freqs']
        mag = q_report['spectrum_mag']
        
        lines = ["\n--- Spectrum Analysis ---"]
        lines.append(f"Peak: {q_report['peak_freq']:.0f}Hz | SNR: {q_report['snr']:.1f}dB | Amp: {q_report['max_amp']:.2f}")
        
        if q_report['is_clipped']: 
            lines.append("!!! WARNING: SIGNAL CLIPPED !!!")
        
        # 绘制 0 - 24kHz (每 2.4kHz 一档)
        for i in range(10):
            start, end = i*2400, (i+1)*2400
            mask = (freqs >= start) & (freqs < end)
            val = np.mean(mag[mask]) if np.any(mask) else 0
            bar = '#' * int(val * 20)
            lines.append(f"{start:>5}-{end:<5}Hz | {bar}")
            
        return "\n".join(lines)