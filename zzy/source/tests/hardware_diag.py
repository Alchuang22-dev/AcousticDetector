# tests/hardware_diag.py
import sys
import os
sys.path.append(os.getcwd())

import numpy as np
import matplotlib.pyplot as plt
import sounddevice as sd
import time
from common.dsp_utils import SignalFactory
from common.config import SystemConfig

def check_hardware_linearity():
    print("=== 硬件线性度与AGC深度诊断工具 (v2.1 Fix) ===")
    
    # 1. 自动寻找 WASAPI 设备
    wasapi_in = None
    wasapi_out = None
    devices = sd.query_devices()
    
    print("\n[设备扫描] 正在寻找 Realtek WASAPI 设备...")
    for idx, dev in enumerate(devices):
        # [Fix] 获取 Host API 名称的正确方法
        hostapi_index = dev['hostapi']
        hostapi_info = sd.query_hostapis(hostapi_index)
        hostapi_name = hostapi_info['name']
        
        # 打印找到的 WASAPI 设备以便调试
        if 'WASAPI' in hostapi_name:
            # print(f"  [{idx}] {dev['name']} ({hostapi_name})") #以此行查看所有WASAPI设备
            
            # 寻找麦克风 (Input)
            if '麦克风阵列 (Realtek' in dev['name'] and dev['max_input_channels'] > 0:
                wasapi_in = idx
                print(f"  -> 找到输入设备 ID {idx}: {dev['name']}")
            
            # 寻找扬声器 (Output)
            if '扬声器 (Realtek' in dev['name'] and dev['max_output_channels'] > 0:
                wasapi_out = idx
                print(f"  -> 找到输出设备 ID {idx}: {dev['name']}")

    # 如果没找到自动的，就用手动指定的 (根据你之前的日志)
    if wasapi_in is None: 
        print("  [警告] 未自动找到 Realtek WASAPI 输入设备，尝试默认 ID 21")
        wasapi_in = 21
    if wasapi_out is None: 
        print("  [警告] 未自动找到 Realtek WASAPI 输出设备，尝试默认 ID 18")
        wasapi_out = 18
    
    print(f"\n[测试配置] 使用设备: IN={wasapi_in}, OUT={wasapi_out}")
    print("请将扬声器对准麦克风 (距离 20-30cm)")
    
    # [关键] 采样率必须匹配系统
    fs = 48000 
    duration = 0.5
    
    # 生成 3 种强度的信号
    amps = [0.1, 0.5, 1.0]
    chirp = SignalFactory.create_chirp(2000, 6000, duration, fs)
    
    recorded_stats = [] # 存 [rms, peak]
    
    for amp in amps:
        print(f"\n---------------------------------------------")
        print(f"--> 测试播放幅度: {amp}")
        sig = chirp * amp
        sig_padded = np.concatenate([np.zeros(int(fs*0.2)), sig, np.zeros(int(fs*0.2))])
        
        try:
            # [尝试] 标准 WASAPI 共享模式
            # 如果依然有非线性，可解开下方 exclusive=True
            # extra_settings = sd.WasapiSettings(exclusive=True)
            
            rec = sd.playrec(
                sig_padded, 
                samplerate=fs, 
                channels=1, 
                dtype='float32',
                device=(wasapi_in, wasapi_out),
                latency='low',
                # extra_settings=extra_settings 
            )
            sd.wait()
        except Exception as e:
            print(f"   [Error] 设备调用失败: {e}")
            print("   提示：请检查采样率 fs 是否与系统默认格式一致 (通常是 48000)")
            return

        # --- 深度分析 ---
        rec_flat = rec.flatten()
        
        # 1. 峰值检测
        peak_amp = np.max(np.abs(rec_flat))
        
        # 2. 削波检测 (统计绝对值 > 0.99 的点)
        clip_count = np.sum(np.abs(rec_flat) > 0.99)
        clip_ratio = clip_count / len(rec_flat)
        
        # 3. 有效信号 RMS (去除静音段)
        signal_part = rec_flat[np.abs(rec_flat) > 0.01]
        if len(signal_part) == 0:
            rms = 0
        else:
            rms = np.sqrt(np.mean(signal_part**2))
            
        print(f"   [读数] RMS能量: {rms:.4f} | 峰值幅度: {peak_amp:.4f}")
        
        if clip_count > 0:
             print(f"   [警告] 检测到数字削波 (Clipping)! 占比: {clip_ratio*100:.2f}%")
             print(f"          这意味着麦克风音量太大，导致信号“撞顶”了。")
        elif peak_amp > 0.9:
             print(f"   [注意] 信号接近已满量程 (Peak > 0.9)")
             
        recorded_stats.append({'rms': rms, 'peak': peak_amp})
        time.sleep(0.5)

    # --- 最终报告 ---
    print("\n=== 最终诊断报告 ===")
    if len(recorded_stats) < 3 or recorded_stats[0]['rms'] == 0:
        print("数据不足，测试失败。")
        return

    r0, r1, r2 = recorded_stats[0]['rms'], recorded_stats[1]['rms'], recorded_stats[2]['rms']
    
    ratio_1 = r1 / r0 if r0 > 0 else 0
    ratio_2 = r2 / r1 if r1 > 0 else 0
    
    print(f"0.1 -> 0.5 增益: {ratio_1:.2f} (理想值 5.0)")
    print(f"0.5 -> 1.0 增益: {ratio_2:.2f} (理想值 2.0)")
    
    print("\n=== 结论建议 ===")
    if recorded_stats[2]['peak'] > 0.98:
        print("🔴 结论：数字削波 (Digital Clipping)")
        print("   原因：输入音量过大，直接顶到了 +/- 1.0 的极限。")
        print("   解决：请在 Windows 声音设置里，把麦克风音量从 100 调到 50-70。")
        
    elif ratio_2 < 1.5:
        print("🟠 结论：动态压缩 (Compression/Limiter)")
        print("   原因：峰值虽然没到 1.0，但被驱动层的压限器强行压下来了。")
        print("   解决：")
        print("   1. 尝试更远距离测试 (防止麦克风物理过载)。")
        print("   2. 尝试修改代码启用 'exclusive=True' (独占模式)。")
        
    else:
        print("🟢 结论：系统线性度良好！")

if __name__ == "__main__":
    check_hardware_linearity()