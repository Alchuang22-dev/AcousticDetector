# dsp_utils.py
import numpy as np
from scipy import signal
import config

def generate_chirp(f_start, f_end, duration=config.CHIRP_DURATION, sr=config.SAMPLE_RATE):
    """生成线性调频信号"""
    t = np.linspace(0, duration, int(sr * duration), endpoint=False)
    # method='linear' 对应 Matlab 默认 chirp
    chirp_sig = signal.chirp(t, f0=f_start, f1=f_end, t1=duration, method='linear')
    # 稍微加一点窗函数平滑边缘，减少咔哒声
    window = np.hanning(len(chirp_sig))
    return chirp_sig * window

def find_signal_start_time(audio_signal, template_chirp, sr=config.SAMPLE_RATE):
    """
    使用互相关查找信号起始位置
    对应 Matlab: [~, p] = max(conv(recvData, z, 'valid'))
    """
    # mode='valid' 仅计算完全重叠的部分，这对应 Matlab 的 conv(..., 'valid')
    # 注意：scipy 的 correlate 与 matlab 的 conv 在卷积翻转上定义略有不同
    # 但用于寻找匹配位置时，直接 correlate 模板即可
    correlation = signal.correlate(audio_signal, template_chirp, mode='valid')
    
    # 取绝对值（因为波形有正负）
    abs_corr = np.abs(correlation)
    
    # 找到最大值的索引
    peak_idx = np.argmax(abs_corr)
    
    # 转换为时间
    return peak_idx / sr

def calculate_distance(delta_anchor, delta_target):
    """
    BeepBeep 核心公式
    Distance = v/2 * (Delta_Anchor - Delta_Target) + Calibrations
    
    Delta_Anchor = (Target到达时刻 - Anchor发出时刻)
    Delta_Target = (Target发出时刻 - Anchor到达时刻)
    """
    # 注意：这里的 delta 是基于各自录音文件的时间差
    # Matlab 逻辑: Result = 343/2 * (p2 - p1 - psub) + dAA + dBB
    # 其中 (p2 - p1) 是 Anchor 测得的时间差 (Delta_Anchor)
    # psub 是 Target 测得的时间差 (Delta_Target)
    
    dist = (config.SPEED_OF_SOUND / 2.0) * (delta_anchor - delta_target)
    dist += config.DIST_AA + config.DIST_BB
    return dist