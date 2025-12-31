import sounddevice as sd
import numpy as np
import platform

def print_separator(title):
    print(f"\n{'='*20} {title} {'='*20}")

def get_host_api_name(index):
    try:
        return sd.query_hostapis(index)['name']
    except:
        return "Unknown"

def inspect_devices():
    print_separator("System Audio Inspection")
    print(f"OS: {platform.system()} {platform.release()}")
    print(f"SoundDevice Lib Version: {sd.__version__}")
    
    # 获取默认设备索引
    default_in, default_out = sd.default.device
    
    devices = sd.query_devices()
    valid_devices = []

    print(f"\n[Available Devices] (Default In: {default_in}, Default Out: {default_out})")
    print(f"{'ID':<4} {'Name':<35} {'API':<10} {'In':<4} {'Out':<4} {'Def SR':<8}")
    print("-" * 75)

    for idx, dev in enumerate(devices):
        mark = ""
        if idx == default_in: mark += "(In)"
        if idx == default_out: mark += "(Out)"
        
        host_api = get_host_api_name(dev['hostapi'])
        
        # 简单过滤一些无效设备
        if dev['max_input_channels'] == 0 and dev['max_output_channels'] == 0:
            continue
            
        print(f"{idx:<4} {dev['name'][:33]:<35} {host_api:<10} {dev['max_input_channels']:<4} {dev['max_output_channels']:<4} {int(dev['default_samplerate']):<8} {mark}")
        
        # Windows下优先推荐 WASAPI
        score = 0
        if "WASAPI" in host_api: score += 10
        if idx == default_in or idx == default_out: score += 5
        if dev['max_input_channels'] > 0 and dev['max_output_channels'] > 0: score += 5
        
        valid_devices.append((score, idx, dev, host_api))

    return valid_devices, default_in, default_out

def test_capability(device_idx, fs=48000):
    """测试指定设备是否支持 48k 全双工"""
    dev_info = sd.query_devices(device_idx)
    max_in = dev_info['max_input_channels']
    max_out = dev_info['max_output_channels']
    
    if max_in == 0 or max_out == 0:
        return False, "Not Full Duplex (Input or Output missing)"

    try:
        # 尝试建立流
        with sd.Stream(device=device_idx, 
                       samplerate=fs, 
                       channels=(max_in, max_out), 
                       dtype='float32',
                       latency='low'):
            pass
        return True, f"OK (In:{max_in}, Out:{max_out})"
    except Exception as e:
        return False, str(e)

def main():
    valid_devices, def_in, def_out = inspect_devices()
    
    print_separator("Configuration Recommendation")
    
    target_fs = 48000
    best_candidate = None
    
    # 策略 1: 优先寻找 Windows WASAPI
    if platform.system() == 'Windows':
        print("[Searching for Windows WASAPI Devices...]")
        wasapi_candidates = [d for d in valid_devices if "WASAPI" in d[3]]
        
        for score, idx, info, api in wasapi_candidates:
            # 必须有输入和输出 (全双工用于声波测距)
            if info['max_input_channels'] > 0 and info['max_output_channels'] > 0:
                print(f"Testing WASAPI Device [{idx}] {info['name']}...", end=" ")
                ok, msg = test_capability(idx, target_fs)
                print(f"-> {msg}")
                if ok:
                    best_candidate = (idx, info)
                    break # 找到第一个可用的 WASAPI 就停止
    
    # 策略 2: 如果没找到 (或不是Windows)，测试默认设备
    if not best_candidate:
        print("\n[Testing Default Device...]")
        # 通常 Input 和 Output 分开，需要合并测试或者分别测试
        # 为了声波测距，最好是一个设备ID (外部声卡) 或者 输入输出分开处理
        # 这里简化处理：尝试用 default_in (如果它也支持输出)
        
        candidate_idx = def_in
        dev_info = sd.query_devices(candidate_idx)
        
        # 如果默认输入设备没有输出通道，尝试寻找一个聚合设备
        if dev_info['max_output_channels'] == 0:
             print(f"Warning: Default Input device {candidate_idx} has no output. Searching for full-duplex device...")
             # 遍历所有设备找全双工
             for score, idx, info, api in sorted(valid_devices, key=lambda x: x[0], reverse=True):
                 if info['max_input_channels'] > 0 and info['max_output_channels'] > 0:
                     print(f"Testing Candidate [{idx}] {info['name']}...", end=" ")
                     ok, msg = test_capability(idx, target_fs)
                     print(f"-> {msg}")
                     if ok:
                         best_candidate = (idx, info)
                         candidate_idx = idx
                         break
        else:
            print(f"Testing Default Device [{candidate_idx}]...", end=" ")
            ok, msg = test_capability(candidate_idx, target_fs)
            print(f"-> {msg}")
            if ok:
                best_candidate = (candidate_idx, dev_info)

    print_separator("Final Result for acoustic_io.py")
    
    if best_candidate:
        idx, info = best_candidate
        print("✅ 推荐配置 (Copy these values to your config):")
        print(f"DEVICE_INDEX = {idx}  # {info['name']}")
        print(f"CHANNELS_IN  = {info['max_input_channels']}")
        print(f"CHANNELS_OUT = {info['max_output_channels']}")
        print(f"SAMPLE_RATE  = {target_fs}")
        print("\n[代码修改建议]")
        print("在 acoustic_io.py 的 start() 方法中:")
        print(f"self.stream = sd.Stream(..., device={idx}, channels=({info['max_input_channels']}, {info['max_output_channels']}), ...)")
    else:
        print("❌ 未找到完美支持 48000Hz 全双工的单一设备。")
        print("建议：请插入外置声卡（如Focusrite, MOTU）或检查 WASAPI 驱动。")

if __name__ == "__main__":
    main()