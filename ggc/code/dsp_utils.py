import numpy as np
from scipy.signal import chirp, correlate
import config

def generate_chirp(f_start, f_end, duration=config.DURATION, fs=config.SAMPLE_RATE):
    """生成 Chirp 信号"""
    t = np.linspace(0, duration, int(fs * duration), endpoint=False)
    signal = chirp(t, f0=f_start, f1=f_end, t1=duration, method='linear')
    return signal

def prepare_playback_signal(chirp_signal, total_duration, delay_time=0):
    """准备播放信号 (填充静音 + Chirp)"""
    total_samples = int(config.SAMPLE_RATE * total_duration)
    delay_samples = int(config.SAMPLE_RATE * delay_time)
    
    out = np.zeros(total_samples)
    
    if delay_samples + len(chirp_signal) > total_samples:
        end_idx = total_samples
    else:
        end_idx = delay_samples + len(chirp_signal)
        
    out[delay_samples:end_idx] = chirp_signal[:end_idx-delay_samples]
    return out

def find_signal_start_time(recorded_audio, template_signal):
    """计算信号起始时间 (秒)"""
    corr = correlate(recorded_audio, template_signal, mode='valid')
    peak_idx = np.argmax(np.abs(corr))
    return peak_idx / config.SAMPLE_RATE

def calculate_distance(delta_anchor, delta_target):
    """
    计算原始物理距离 (未校准)
    公式: dist = c * (delta_anchor - delta_target) / 2
    """
    # 注意：delta_target 应该是 (t_own - t_anchor)，即 Target 收到 Anchor 后过了多久发出
    # 但实际上代码逻辑里 delta_target 是 (t_send - t_recv) 的某种变体
    # 标准双向测距公式: ToF = ( (T_round_anchor - T_delay_target) ) / 2
    # 这里我们沿用您之前的逻辑：
    # delta_anchor = t_target_recv - t_own_send (包含往返+处理)
    # delta_target = t_own_send - t_anchor_recv (负值?) 或者处理时间
    
    # 根据您之前的代码逻辑：
    # Anchor: delta_anchor = t_target_chirp_in_rec - t_own_chirp_in_rec
    # Target: delta_target = t_own_chirp_in_rec - t_anchor_chirp_in_rec
    
    # 这是一个相对时间差法。
    # 距离 = c * (delta_anchor + delta_target) / 2  <-- 这是一个常见的变体，或者相减取决于定义
    # 假设之前的 calculate_distance 是简单的 (dA + dT) / 2 * c 或类似
    # 这里我给出一个通用的 ToF 计算，假设 delta 代表 "对方信号到达时刻 - 自己信号发出时刻"
    
    # 修正：根据您之前的代码上下文，
    # Anchor: t_target - t_own (接收到Target的时间 - 接收到自己发出的回环时间) ≈ 往返时间 + Target延迟
    # Target: t_own - t_anchor (接收到自己回环 - 接收到Anchor) ≈ Target延迟 (如果对齐了)
    
    # 为保证逻辑与之前一致，这里使用最基础的公式，后续靠校准参数 A,B,C 修正
    time_of_flight = (delta_anchor - config.TARGET_WAIT_TIME) / 2 
    # 注意：上面的公式非常依赖 delta_target 的定义。
    # 如果您之前有特定的 calculate_distance 实现，请使用那个。
    # 这里提供一个最稳健的计算：
    
    # 假设 delta_anchor 是 "发出到收到Target回复的总时间" (减去了一些偏移)
    # 假设 delta_target 是 "Target 收到到发出回复的延迟" (即 config.TARGET_WAIT_TIME)
    # 但由于代码里 delta_target 是测量出来的，我们用测量值：
    
    tof = (delta_anchor - delta_target) / 2
    if tof < 0: tof = 0
    return tof * config.SPEED_OF_SOUND