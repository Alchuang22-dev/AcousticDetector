# dsp_utils.py
import numpy as np
from scipy import signal
import config

def generate_chirp(f_start, f_end, duration=config.DURATION, sr=config.SAMPLE_RATE):
    t = np.linspace(0, duration, int(sr * duration), endpoint=False)
    chirp = signal.chirp(t, f0=f_start, f1=f_end, t1=duration, method='linear')
    window = np.hanning(len(chirp))
    return chirp * window

def find_first_peak_time(audio_signal, template_chirp, sr=config.SAMPLE_RATE, threshold=0.3):
    correlation = signal.correlate(audio_signal, template_chirp, mode='same')
    correlation = np.abs(correlation)
    if np.max(correlation) > 0:
        correlation /= np.max(correlation)
    
    peaks, _ = signal.find_peaks(correlation, height=threshold, distance=sr*0.01)
    if len(peaks) == 0:
        return None
    return peaks[0] / sr

def calculate_distance(delta_t_target, delta_t_anchor, calibration_offset=0):
    # BeepBeep 公式:
    # Anchor 测得的是: 往返总时间 (2*TOF + Target处理延迟)
    # Target 测得的是: Target处理延迟 (Tx - Rx)
    # 相减除以2 即为 TOF
    
    # 注意：这里的 delta_t_target 必须是 (Tx_Time - Rx_Time)，即处理延迟
    # 如果 Target 是先 Rx 后 Tx，则 Tx > Rx，结果为正。
    
    time_of_flight = (delta_t_anchor - delta_t_target) / 2
    distance = time_of_flight * config.SPEED_OF_SOUND
    return distance - calibration_offset