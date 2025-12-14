# dsp_utils.py
import numpy as np
from scipy import signal
import config

def generate_chirp(duration, fs, f_start, f_end):
    """生成线性调频信号 (Chirp)"""
    t = np.linspace(0, duration, int(fs * duration), endpoint=False)
    chirp_signal = signal.chirp(t, f0=f_start, f1=f_end, t1=duration, method='linear')
    # 应用汉宁窗以减少频谱泄漏，平滑信号边缘
    window = np.hanning(len(chirp_signal))
    return chirp_signal * window

def find_peaks_time(recorded_audio, reference_chirp, fs):
    """
    使用互相关查找信号中的Chirp位置
    返回: 两个最强峰值的时间点 (秒)，按时间排序
    """
    # 1. 互相关计算
    # mode='valid' 或 'same' 或 'full'。这里用full能看到完整的滞后
    correlation = signal.correlate(recorded_audio, reference_chirp, mode='full')
    abs_corr = np.abs(correlation)
    
    # 2. 寻找峰值
    # height设定为最大值的30%，防止噪音误判
    # distance设定为Chirp长度对应的点数，防止同一个Chirp内检测出多个峰
    min_dist = len(reference_chirp)
    peaks, properties = signal.find_peaks(abs_corr, height=np.max(abs_corr)*0.3, distance=min_dist)
    
    # 3. 获取峰值对应的索引
    # 互相关结果的索引与原始信号时间的对应关系需要修正
    # correlate 'full' 模式下，滞后0在索引 len(ref)-1 处
    lags = signal.correlation_lags(len(recorded_audio), len(reference_chirp), mode='full')
    peak_lags = lags[peaks]
    
    # 转换为时间
    peak_times = peak_lags / fs
    
    # 过滤掉负时间的峰值（如果有的话）
    peak_times = peak_times[peak_times >= 0]
    
    # 按峰值高度排序，取前两个最强的（一个是自己的，一个是对方的）
    # 注意：find_peaks返回的peaks是索引，properties['peak_heights']是高度
    sorted_indices = np.argsort(properties['peak_heights'])[::-1]
    top_peaks_indices = peaks[sorted_indices[:2]]
    
    # 将索引转回时间并排序（t1, t2）
    final_lags = lags[top_peaks_indices]
    final_times = np.sort(final_lags / fs)
    
    return final_times

def calculate_distance(t_target_diff, t_anchor_diff, calibration_offset=0.0):
    """
    计算距离
    t_target_diff = tA3 - tA1 (Target上收到两个信号的时间差)
    t_anchor_diff = tB3 - tB1 (Anchor上收到两个信号的时间差)
    """
    # 核心公式: D = c/2 * (Delta_Target - Delta_Anchor)
    # 理论上 Delta_Target 应该大于 Delta_Anchor
    time_of_flight = (t_target_diff - t_anchor_diff) / 2.0
    distance = config.SOUND_SPEED * time_of_flight
    
    # 加上校准偏移量 (处理硬件固有延迟)
    return distance - calibration_offset