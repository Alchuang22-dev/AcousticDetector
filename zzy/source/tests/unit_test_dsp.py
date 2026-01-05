# tests/unit_test_dsp.py
import sys
import os
sys.path.append(os.getcwd())

import numpy as np
import matplotlib.pyplot as plt
from common.dsp_utils import SignalProcessor, SignalFactory
from common.config import SystemConfig

def test_correlation_accuracy():
    print("=== DSP 算法单元测试 ===")
    
    proc = SignalProcessor()
    fs = SystemConfig.SAMPLE_RATE
    
    # 1. 生成模板信号
    template = SignalFactory.create_chirp(2000, 6000, 0.05, fs)
    
    # 2. 模拟录音场景
    # 场景：0.5秒处有一个自听峰，1.2345秒处有一个 Target 峰 (弱)
    total_len = 2.0 # 秒
    recording = np.zeros(int(total_len * fs))
    
    # 注入信号
    idx_1 = int(0.5 * fs) # 真实位置 1
    idx_2 = int(1.2345 * fs) # 真实位置 2
    
    # 叠加信号 (模拟衰减)
    recording[idx_1:idx_1+len(template)] += template * 1.0  # 强自听
    recording[idx_2:idx_2+len(template)] += template * 0.1  # 弱回声
    
    # 添加高斯白噪声
    noise = np.random.normal(0, 0.01, len(recording))
    recording += noise
    
    print(f"注入延迟: t1={0.5:.5f}s, t2={1.2345:.5f}s")
    
    # 3. 运行算法
    corr = proc.calculate_correlation(recording, template)
    abs_corr = np.abs(corr)
    
    # 简单的寻峰逻辑 (模拟 LogicController)
    # 注意：Correlation 导致的峰值位置会有偏移，需要减去 len(template) 或使用 mode='valid'
    # 这里假设 calculate_correlation 使用 mode='full'
    # 峰值通常出现在 lag = delay 处 (需根据具体 correlate 实现调整)
    
    # 我们直接找最大的两个峰
    import scipy.signal as signal
    peaks, _ = signal.find_peaks(abs_corr, height=np.max(abs_corr)*0.05, distance=fs*0.1)
    
    print(f"检测到 {len(peaks)} 个峰值")
    
    detected_times = []
    # 修正因子：scipy correlate full mode 的峰值位置通常在 index - (len(template)-1)
    # 具体取决于 dsp_utils 的实现。假设是 standard full correlation:
    offset_correction = 0 
    
    for p in peaks:
        # 这里只是演示，具体对齐需要看 dsp_utils 内部是 full 还是 valid
        # 假设 dsp_utils 返回的是与 recording 等长的 valid 模式，或者做了 padding
        t = proc.sample_to_time(p)
        detected_times.append(t)
        print(f"  > Peak index: {p}, Time: {t:.5f}s, Amp: {abs_corr[p]:.2f}")

    # 4. 验证相对距离
    if len(detected_times) >= 2:
        delta = detected_times[1] - detected_times[0]
        truth = 1.2345 - 0.5
        error = abs(delta - truth)
        print(f"\n计算差值: {delta:.5f}s")
        print(f"真实差值: {truth:.5f}s")
        print(f"误差: {error*1000:.3f} ms") # 应该是微秒级
        
        if error < 0.001:
            print("[通过] 算法精度符合要求")
        else:
            print("[失败] 算法误差过大，请检查相关函数模式(full/valid)对齐问题")

if __name__ == "__main__":
    test_correlation_accuracy()