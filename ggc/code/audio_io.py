# audio_io.py
import sounddevice as sd
import numpy as np
import threading
import queue
import time
import platform
import config

class AudioEngine:
    def __init__(self):
        self.cfg = config
        self.running = False
        
        # 基础队列 (用于UI波形显示)
        self.rx_queue = queue.Queue()
        
        # 测距专用状态
        self.in_precision_mode = False
        self.precision_tx_data = None
        self.precision_rx_data = None
        self.precision_idx = 0
        self.precision_total = 0
        self.precision_complete_event = threading.Event()
        
        # 线程句柄
        self.stream = None

    def _get_hardware_config(self):
        system = platform.system()
        # 强制策略：输入尽量单声道，输出根据系统适配
        # Windows WASAPI 通常需要匹配硬件通道数
        if system == 'Windows':
            return 1, 2 # 尝试 Input=1, Output=2
        else:
            return 1, 2

    def start(self):
        if self.running: return
        
        try:
            # 自动寻找最佳设备 (Windows下优先WASAPI)
            device = None
            if platform.system() == 'Windows':
                host_api = sd.query_hostapis()
                for i, api in enumerate(host_api):
                    if 'WASAPI' in api['name']:
                        # 简单策略：不指定具体设备ID，让SD自动选默认的WASAPI设备
                        # 如果需要更精细的控制，需要遍历 query_devices
                        pass

            print(f"[AudioEngine] Starting Stream Rate={self.cfg.SAMPLE_RATE}")
            
            self.stream = sd.Stream(
                samplerate=self.cfg.SAMPLE_RATE,
                channels=(1, 2), # In=1 (Mono), Out=2 (Stereo)
                dtype='float32',
                callback=self._hardware_callback,
                latency='low',
                blocksize=0,
                device=device
            )
            self.stream.start()
            self.running = True
            print("[AudioEngine] Stream Running.")
            
        except Exception as e:
            print(f"[AudioEngine] Start Failed: {e}")
            # 降级策略：尝试默认设置
            try:
                print("[AudioEngine] Retrying with default settings...")
                self.stream = sd.Stream(
                    samplerate=self.cfg.SAMPLE_RATE,
                    channels=1, # 尝试全单声道
                    dtype='float32',
                    callback=self._hardware_callback
                )
                self.stream.start()
                self.running = True
            except Exception as e2:
                print(f"[AudioEngine] Fatal Error: {e2}")
                self.running = False

    def stop(self):
        self.running = False
        if self.stream:
            self.stream.stop()
            self.stream.close()

    def _hardware_callback(self, indata, outdata, frames, time_info, status):
        """
        核心回调：
        1. 强制只使用 indata 的第0个通道。
        2. 强制将单声道数据复制到 outdata 的两个通道（避免只有一边有声）。
        """
        if status:
            pass # 忽略欠载/过载警告，避免刷屏

        # === 模式 A: 高精度测距 ===
        if self.in_precision_mode:
            remain = self.precision_total - self.precision_idx
            if remain <= 0:
                outdata.fill(0)
                return

            n_copy = min(frames, remain)
            
            # Tx: 取出单声道数据
            chunk_tx = self.precision_tx_data[self.precision_idx : self.precision_idx + n_copy]
            
            # Output Mapping: Mono -> Stereo (强制双声道输出相同内容)
            if outdata.shape[1] >= 2:
                outdata[:n_copy, 0] = chunk_tx[:, 0]
                outdata[:n_copy, 1] = chunk_tx[:, 0]
            else:
                outdata[:n_copy] = chunk_tx

            # Rx: 只取第0通道
            chunk_rx = indata[:n_copy, 0].reshape(-1, 1)
            self.precision_rx_data[self.precision_idx : self.precision_idx + n_copy] = chunk_rx
            
            # 补零
            if n_copy < frames:
                outdata[n_copy:] = 0

            self.precision_idx += n_copy
            
            if self.precision_idx >= self.precision_total:
                self.in_precision_mode = False
                self.precision_complete_event.set()
            return

        # === 模式 B: 空闲/监听 ===
        # 仅用于波形显示，不发声
        outdata.fill(0)
        # 放入队列供UI读取 (降采样以减少开销)
        if not self.rx_queue.full():
            # Copy data to avoid buffer overwrite issues
            self.rx_queue.put_nowait(indata[:, 0].copy())

    def measure_precision_sequence(self, signal_to_play, delay_seconds, rec_duration_seconds):
        """
        执行一次精确的 播放-录音 循环
        """
        if not self.running:
            print("[AudioEngine] Error: Stream not running")
            return np.array([])

        fs = self.cfg.SAMPLE_RATE
        total_samples = int(rec_duration_seconds * fs)
        delay_samples = int(delay_seconds * fs)
        
        # 1. 准备 Tx Buffer (Mono)
        full_tx = np.zeros((total_samples, 1), dtype=np.float32)
        sig_len = len(signal_to_play)
        
        start_idx = delay_samples
        if start_idx + sig_len <= total_samples:
            full_tx[start_idx : start_idx + sig_len, 0] = signal_to_play
        else:
            valid = total_samples - start_idx
            if valid > 0:
                full_tx[start_idx:, 0] = signal_to_play[:valid]

        # 2. 准备 Rx Buffer
        self.precision_rx_data = np.zeros((total_samples, 1), dtype=np.float32)
        self.precision_tx_data = full_tx
        self.precision_total = total_samples
        self.precision_idx = 0
        self.precision_complete_event.clear()
        
        # 3. 触发原子切换
        self.in_precision_mode = True
        
        # 4. 等待
        if not self.precision_complete_event.wait(timeout=rec_duration_seconds + 1.0):
            print("[AudioEngine] Timeout!")
            self.in_precision_mode = False
            return np.array([])
            
        return self.precision_rx_data.flatten()