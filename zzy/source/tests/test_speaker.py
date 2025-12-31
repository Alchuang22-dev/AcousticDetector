import sounddevice as sd
import numpy as np

def test_speaker():
    print("="*60)
    print("🔊 Mac 扬声器通道测试")
    print("="*60)
    
    # 1. 列出设备
    print("\n[设备列表]")
    devices = sd.query_devices()
    for idx, dev in enumerate(devices):
        if dev['max_output_channels'] > 0:
            print(f"  ID {idx}: {dev['name']} (Out Ch={dev['max_output_channels']}, Rate={dev['default_samplerate']})")
            
    # 2. 假设使用日志中的 Device 1
    TARGET_DEV = 1
    SAMPLE_RATE = 48000
    
    print(f"\n[测试] 尝试在设备 ID {TARGET_DEV} 上播放 48kHz 正弦波...")
    
    # 生成 1秒 的 440Hz 正弦波 (立体声)
    t = np.linspace(0, 1, SAMPLE_RATE)
    tone = np.sin(2 * np.pi * 440 * t).astype(np.float32) * 0.5
    stereo_tone = np.column_stack((tone, tone)) # 双声道
    
    try:
        # 强制使用 (1, 2) 通道配置，模拟主程序环境
        # 注意：这里我们只测播放，所以 input channels 设为 0 或 1 均可，
        # 但为了复现问题，我们尝试打开全双工
        sd.play(stereo_tone, samplerate=SAMPLE_RATE, device=TARGET_DEV, blocking=True)
        print("✅ 播放命令执行完毕。")
        print("❓ 你听到 '哔————' 的声音了吗？")
        
        if not input("   输入 y 确认听到，n 未听到: ").lower().startswith('y'):
            print("\n❌ 问题确认：程序虽然运行但没声音。")
            print("   -> 请务必检查 '音频 MIDI 设置' 中的采样率是否为 48000.0 Hz")
        else:
            print("\n✅ 扬声器工作正常。")
            
    except Exception as e:
        print(f"\n❌ 播放报错: {e}")

if __name__ == "__main__":
    test_speaker()