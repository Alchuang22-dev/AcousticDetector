# tests/hardware_diag.py
import sys
import os
sys.path.append(os.getcwd()) # 确保能导入 common

import numpy as np
import matplotlib.pyplot as plt
import sounddevice as sd
import time
from common.dsp_utils import SignalFactory
from common.config import SystemConfig

def check_hardware_linearity():
    print("=== 硬件线性度与AGC检测工具 ===")
    print("请将扬声器对准麦克风 (距离 10-20cm)")
    
    fs = 44100
    duration = 0.5
    
    # 生成 3 种强度的 Chirp 信号
    amps = [0.1, 0.5, 1.0]
    chirp = SignalFactory.create_chirp(2000, 6000, duration, fs)
    
    recorded_rms = []
    
    for amp in amps:
        print(f"\n--> 测试播放幅度: {amp}")
        sig = chirp * amp
        # 补静音防止截断
        sig_padded = np.concatenate([np.zeros(fs), sig, np.zeros(fs)])
        
        # 录播
        rec = sd.playrec(sig_padded, samplerate=fs, channels=1, dtype='float32')
        sd.wait()
        
        # 简单的能量检测
        rec_signal = rec.flatten()
        # 截取中间有信号的部分 (粗略)
        signal_part = rec_signal[np.abs(rec_signal) > 0.01]
        
        if len(signal_part) == 0:
            print("   [警告] 未检测到任何信号！请检查麦克风音量或权限。")
            recorded_rms.append(0)
            continue
            
        rms = np.sqrt(np.mean(signal_part**2))
        print(f"   录音 RMS: {rms:.4f}")
        recorded_rms.append(rms)
        
        time.sleep(0.5)

    # 线性度分析
    print("\n=== 分析报告 ===")
    if recorded_rms[0] == 0:
        print("测试失败：无输入信号")
        return

    # 理论上 RMS_0.5 应该是 RMS_0.1 的 5 倍
    ratio_1 = recorded_rms[1] / recorded_rms[0] if recorded_rms[0] > 0 else 0
    # 理论上 RMS_1.0 应该是 RMS_0.5 的 2 倍
    ratio_2 = recorded_rms[2] / recorded_rms[1] if recorded_rms[1] > 0 else 0
    
    print(f"0.1 -> 0.5 放大倍数 (理论 5.0): {ratio_1:.2f}")
    print(f"0.5 -> 1.0 放大倍数 (理论 2.0): {ratio_2:.2f}")
    
    if ratio_1 < 3.0 or ratio_2 < 1.5:
        print("\n[严重警告] 检测到非线性响应！AGC (自动增益) 可能已开启。")
        print("请在 Windows 声音设置 -> 录制 -> 属性 -> 增强 中关闭所有音效。")
    else:
        print("\n[通过] 硬件响应线性度良好。")

    # 绘制波形供人工检查
    plt.figure()
    plt.plot(rec)
    plt.title(f"Last Recording (Amp=1.0)")
    plt.show()

if __name__ == "__main__":
    check_hardware_linearity()