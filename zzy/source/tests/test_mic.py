import sounddevice as sd
import numpy as np
import scipy.io.wavfile as wav
import time
import os

def test_microphone():
    print("=" * 60)
    print("🎙️  Mac 麦克风诊断工具")
    print("=" * 60)
    
    # 1. 列出所有设备，方便查看 ID
    print("\n[1/4] 扫描音频设备列表...")
    try:
        devices = sd.query_devices()
        print(devices)
        
        # 自动寻找默认输入设备
        default_in = sd.query_devices(kind='input')
        print(f"\n✅ 默认输入设备: {default_in['name']} (ID: {default_in['index']})")
        print(f"   支持通道数: {default_in['max_input_channels']}")
    except Exception as e:
        print(f"❌ 无法查询设备: {e}")
        return

    # 2. 准备录音
    DURATION = 5  # 录音时长
    FS = 48000    # 采样率
    CHANNELS = 1  # Mac 麦克风通常是单声道，强制立体声可能会报错
    
    print(f"\n[2/4] 准备录音 ({DURATION}秒)...")
    print("   请对着麦克风说话、吹气或拍手...")
    for i in range(3, 0, -1):
        print(f"   倒计时 {i}...")
        time.sleep(1)
    
    try:
        # 3. 开始录音
        print("\n   🔴 正在录音... (REC)")
        recording = sd.rec(int(DURATION * FS), samplerate=FS, channels=CHANNELS, dtype='float32')
        
        # 实时显示音量条 (简单的 ASCII 动画)
        for _ in range(DURATION * 2):
            sd.sleep(500)
            # 获取当前流的片段不太容易，这里主要靠 sd.rec 的后台处理
            # 录音是阻塞/异步的，这里简单的 sleep 等待
        
        sd.wait() # 确保录音完成
        print("   ⏹️  录音结束")
        
        # 4. 信号分析 (关键步骤)
        print("\n[3/4] 信号分析报告:")
        
        # 计算峰值和 RMS
        peak = np.max(np.abs(recording))
        rms = np.sqrt(np.mean(recording**2))
        
        print(f"   📊 峰值振幅 (Peak): {peak:.6f} (范围 0.0-1.0)")
        print(f"   🌊 平均能量 (RMS):  {rms:.6f}")
        
        # 智能诊断
        if peak == 0.0:
            print("\n   ❌ [严重故障] 录到的全是静音 (0.0)！")
            print("   👉 原因 1: 终端没有麦克风权限 (最可能)。请去 系统设置 -> 隐私 -> 麦克风 开启权限。")
            print("   👉 原因 2: 输入音量被拉到了 0。")
        elif peak < 0.01:
            print("\n   ⚠️ [信号极弱] 几乎听不见。")
            print("   👉 请检查 系统设置 -> 声音 -> 输入 -> 输入音量 是否太小。")
            print("   👉 或者是 麦克风模式 开启了“语音隔离”，滤掉了非人声。")
        else:
            print("\n   ✅ [信号正常] 麦克风工作良好。")

        # 5. 保存文件回放
        filename = "mic_test_output.wav"
        # 归一化并转为 16-bit PCM
        if peak > 0:
            normalized = recording / peak * 0.9
            wav_data = (normalized * 32767).astype(np.int16)
        else:
            wav_data = recording.astype(np.int16)
            
        wav.write(filename, FS, wav_data)
        print(f"\n[4/4] 已保存录音文件: {os.path.abspath(filename)}")
        print("   👉 请在 Finder 中找到并播放此文件，确认声音是否清晰。")
        
        # 尝试自动播放 (仅限 Mac)
        os.system(f"afplay {filename}")

    except Exception as e:
        print(f"\n❌ 录音过程发生错误: {e}")
        if "Invalid number of channels" in str(e):
            print("   💡 提示: 尝试修改脚本中的 CHANNELS = 2 试试。")

if __name__ == "__main__":
    test_microphone()