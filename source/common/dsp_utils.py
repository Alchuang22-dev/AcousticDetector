# common/dsp_utils.py
import numpy as np
import scipy.signal as signal
from .config import SystemConfig

class SignalFactory:
    """信号工厂：负责生成正交 Chirp 和 Tone 信号"""
    
    @staticmethod
    def create_chirp(start_freq, end_freq, duration, fs=44100):
        t = np.linspace(0, duration, int(fs * duration))
        # 使用线性 Chirp
        # 加上汉宁窗消除旁瓣
        w = np.hanning(len(t))
        sig = signal.chirp(t, f0=start_freq, f1=end_freq, t1=duration, method='linear')
        return sig * w

    @staticmethod
    def create_tone(freq, duration, fs=44100):
        t = np.linspace(0, duration, int(fs * duration))
        # 纯正弦波，用于相位追踪
        return np.sin(2 * np.pi * freq * t)

class SignalProcessor:
    
    """
    纯纯的测试函数
    """
    @staticmethod
    def analyze_signal_quality(recording, fs=44100):
        """
        [新增] 分析信号质量：频谱分布、SNR、削波检测
        """
        # 1. 削波检测 (Clipping)
        max_amp = np.max(np.abs(recording))
        is_clipped = max_amp > 0.99
        
        # 2. 频谱分析 (FFT)
        n = len(recording)
        if n == 0: return {}
        
        freqs = np.fft.rfftfreq(n, d=1/fs)
        mag = np.abs(np.fft.rfft(recording))
        
        # 归一化幅度
        mag = mag / np.max(mag) if np.max(mag) > 0 else mag
        
        # 找到能量最集中的频率 (Peak Frequency)
        peak_freq = freqs[np.argmax(mag)]
        
        # 计算带内能量占比 (以 2k-6k 为例，可视情况参数化)
        target_band_mask = (freqs >= 2000) & (freqs <= 6000)
        in_band_energy = np.sum(mag[target_band_mask]**2)
        total_energy = np.sum(mag**2)
        energy_ratio = in_band_energy / total_energy if total_energy > 0 else 0
        
        # 3. 估算 SNR (简单版: 峰值 / 平均底噪)
        # 假设信号稀疏，底噪约为中位数或均值
        noise_floor = np.median(mag)
        snr = 20 * np.log10(np.max(mag) / noise_floor) if noise_floor > 0 else 0
        
        return {
            "max_amp": max_amp,
            "is_clipped": is_clipped,
            "peak_freq": peak_freq,
            "energy_ratio": energy_ratio,
            "snr": snr,
            "spectrum_mag": mag, # 原始频谱数据
            "freqs": freqs
        }

    @staticmethod
    def render_ascii_spectrum(quality_report, num_bins=10):
        """
        [新增] 在终端绘制 ASCII 频谱图
        """
        if not quality_report: return "No Data"
        
        freqs = quality_report['freqs']
        mag = quality_report['spectrum_mag']
        
        # 将频率范围 (0 ~ 22kHz) 分桶
        max_f = freqs[-1]
        bin_width = max_f / num_bins
        
        lines = ["\n--- Spectrum Analysis ---"]
        lines.append(f"Peak: {quality_report['peak_freq']:.0f}Hz | SNR: {quality_report['snr']:.1f}dB | Amp: {quality_report['max_amp']:.2f}")
        if quality_report['is_clipped']:
            lines.append("!!! WARNING: SIGNAL CLIPPED !!!")
            
        for i in range(num_bins):
            start_f = i * bin_width
            end_f = (i + 1) * bin_width
            
            # 取该频段内的最大能量
            mask = (freqs >= start_f) & (freqs < end_f)
            if np.any(mask):
                bin_val = np.mean(mag[mask]) # 或者 np.max
            else:
                bin_val = 0
                
            # 绘制条形
            bar_len = int(bin_val * 20) # 20 chars max
            bar = '#' * bar_len
            lines.append(f"{int(start_f):>5}-{int(end_f):<5}Hz | {bar}")
            
        return "\n".join(lines)
    
    @staticmethod
    def generate_chirp():
        """
        生成标准线性调频信号 (Chirp)
        未来可在此处扩展 generate_beacon() 支持复杂编码
        """
        cfg = SystemConfig
        t = np.linspace(0, cfg.CHIRP_DURATION, int(cfg.SAMPLE_RATE * cfg.CHIRP_DURATION))
        # 使用线性扫频
        chirp = signal.chirp(t, f0=cfg.F_START, f1=cfg.F_END, t1=cfg.CHIRP_DURATION, method='linear')
        
        # 简单的汉宁窗，减少频谱泄露
        window = np.hanning(len(chirp))
        return chirp * window

    @staticmethod
    def calculate_correlation(recorded_signal, template_signal):
        """
        计算互相关 (Cross-Correlation)
        """
        # 使用 mode='valid' 或 'full' 视情况而定，这里推荐 full 以获得完整时延谱
        corr = signal.correlate(recorded_signal, template_signal, mode='full')
        return np.abs(corr)

    @staticmethod
    def find_beepbeep_peaks(correlation_data, min_distance_sec=0.05):
        """
        BeepBeep 核心算法：在互相关结果中寻找两个主峰
        1. Peak A: 自听信号 (设备听到自己发出的声音)
        2. Peak B: 对端信号 (设备听到对方发出的声音)
        
        返回: (index_peak_1, index_peak_2, valid_flag)
        """
        cfg = SystemConfig
        min_dist = int(cfg.SAMPLE_RATE * min_distance_sec)
        
        # 寻找峰值，高度阈值为最大值的 30%
        max_val = np.max(correlation_data)
        peaks, _ = signal.find_peaks(correlation_data, height=max_val * 0.3, distance=min_dist)
        
        # 排序峰值（按时间顺序）
        sorted_peaks = np.sort(peaks)
        
        if len(sorted_peaks) >= 2:
            # 取最显著的前两个峰（通常就是自听和回声）
            # 注意：在实际复杂环境中，可能需要更复杂的逻辑来排除杂波
            return sorted_peaks[0], sorted_peaks[1], True
        else:
            return 0, 0, False

    @staticmethod
    def sample_to_time(sample_count):
        return sample_count / SystemConfig.SAMPLE_RATE
    
    @staticmethod
    def generate_orthogonal_signals():
        """
        生成两组正交信号，分别用于 Anchor 和 Target
        策略：频分复用 (FDM) 或 斜率正交 (Up/Down Chirp)
        这里采用 Up/Down Chirp，即使在同频段也有较好的正交性
        """
        cfg = SystemConfig
        # Anchor: Up Chirp (2k -> 6k)
        sig_anchor = SignalFactory.create_chirp(cfg.F_START, cfg.F_END, cfg.CHIRP_DURATION, cfg.SAMPLE_RATE)
        
        # Target: Down Chirp (6k -> 2k)
        # 这样互相关时，A跟B的相关性极低，解决了“信号冲突”
        sig_target = SignalFactory.create_chirp(cfg.F_END, cfg.F_START, cfg.CHIRP_DURATION, cfg.SAMPLE_RATE)
        
        return sig_anchor, sig_target

    @staticmethod
    def phase_track(received_tone, ref_freq, fs=44100):
        """
        Tone 信号处理：计算相位变化 (用于高刷新率追踪)
        简单实现：I/Q 解调
        """
        t = np.arange(len(received_tone)) / fs
        # 生成参考 I/Q 本振
        ref_i = np.cos(2 * np.pi * ref_freq * t)
        ref_q = np.sin(2 * np.pi * ref_freq * t)
        
        # 混频 + 低通滤波 (简化为求均值)
        i = np.mean(received_tone * ref_i)
        q = np.mean(received_tone * ref_q)
        
        # 计算相位
        phase = np.arctan2(q, i)
        return phase