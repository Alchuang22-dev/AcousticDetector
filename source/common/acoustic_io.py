# common/acoustic_io.py
import sounddevice as sd
import numpy as np
import threading
import queue
import time
import collections
from .config import SystemConfig
from .logger import setup_logger

logger = setup_logger("AudioIO")

class AudioFrame:
    """音频帧封装，包含精确的硬件时间戳"""
    def __init__(self, data, adc_time, dac_time):
        self.data = data
        self.adc_time = adc_time # 硬件录音时刻
        self.dac_time = dac_time # 硬件播放时刻

class AudioEngine:
    def __init__(self):
        self.cfg = SystemConfig
        self.running = False
        
        # --- 线程通信队列 ---
        self.tx_queue = queue.Queue() # 发送队列
        self.rx_queue = queue.Queue() # 接收队列 (带时间戳)
        
        # --- 独立工作线程 ---
        self.rx_worker = threading.Thread(target=self._rx_worker_loop, daemon=True)
        self.tx_worker = threading.Thread(target=self._tx_worker_loop, daemon=True)
        
        # 环形缓冲区 (用于回溯) - 仅存储原始数据
        self.history_buffer = collections.deque(maxlen=int(self.cfg.SAMPLE_RATE * 5))
        self.history_lock = threading.Lock()

    def start(self):
        if self.running: return
        self.running = True
        
        # 启动底层音频流 (Callback)
        self.stream = sd.Stream(
            samplerate=self.cfg.SAMPLE_RATE,
            channels=1,
            dtype='float32',
            callback=self._hardware_callback,
            latency='low' 
        )
        self.stream.start()
        
        # 启动上层处理线程
        self.rx_worker.start()
        self.tx_worker.start()
        logger.info("Audio Engine & Workers Started")

    def stop(self):
        self.running = False
        if hasattr(self, 'stream'):
            self.stream.stop()
            self.stream.close()

    def _hardware_callback(self, indata, outdata, frames, time_info, status):
        """
        [极高优先级] 硬件回调，严禁耗时操作
        time_info 包含底层硬件时钟 (ADC/DAC time)
        """
        if status:
            print(f"[AudioHW] Status: {status}")

        # 1. 录音数据推入 RX 队列 (附带硬件时间戳)
        # copy() 是必须的，因为 indata 在回调结束后会被复用
        rx_frame = AudioFrame(indata.copy(), time_info.inputBufferAdcTime, time_info.outputBufferDacTime)
        self.rx_queue.put_nowait(rx_frame)

        # 2. 播放数据从 TX 队列拉取
        try:
            # 尝试获取一段数据
            # 注意：实际工程中这里需要更复杂的 RingBuffer 处理来保证连续播放
            # 这里简化为：如果有任务就播，没任务就静音
            data = self.tx_queue.get_nowait()
            chunk_len = len(data)
            if chunk_len >= frames:
                outdata[:] = data[:frames].reshape(-1, 1)
                # (TODO: 剩余数据应该放回队列头，这里简化忽略)
            else:
                outdata[:chunk_len] = data.reshape(-1, 1)
                outdata[chunk_len:] = 0
        except queue.Empty:
            outdata.fill(0)

    def _rx_worker_loop(self):
        """[分线程 1] 专门负责搬运录音数据到历史 Buffer，并可做预处理"""
        logger.info("RX Worker Started")
        while self.running:
            try:
                frame = self.rx_queue.get(timeout=1.0)
                # 将数据存入回溯 Buffer
                with self.history_lock:
                    self.history_buffer.extend(frame.data[:, 0])
                
                # 这里可以加实时 RMS 计算等轻量级分析
                # rms = np.sqrt(np.mean(frame.data**2))
            except queue.Empty:
                continue

    def _tx_worker_loop(self):
        """[分线程 2] 专门负责管理发送调度 (未来可扩展为持续发波)"""
        logger.info("TX Worker Started")
        while self.running:
            time.sleep(0.1) # Idle wait

    def play_pulse(self, signal_data):
        """外部调用接口"""
        self.tx_queue.put(signal_data.astype(np.float32))

    def get_history(self, duration):
        """获取最近 N 秒的录音"""
        samples = int(duration * self.cfg.SAMPLE_RATE)
        with self.history_lock:
            if len(self.history_buffer) < samples:
                return np.array(self.history_buffer)
            else:
                # 这种切片方式效率一般，但够用
                return np.array(list(self.history_buffer)[-samples:])