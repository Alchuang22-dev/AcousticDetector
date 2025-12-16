# common/dsp_utils.py
import numpy as np
import scipy.signal as signal
from .config import SystemConfig

class SignalProcessor:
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