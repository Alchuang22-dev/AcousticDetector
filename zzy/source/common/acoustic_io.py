# common/acoustic_io.py
import sounddevice as sd
import numpy as np
import threading
import queue
import time
import collections
import platform
from .config import SystemConfig
from .logger import setup_logger

logger = setup_logger("AudioIO")

class AudioFrame:
    def __init__(self, data, adc_time, dac_time):
        self.data = data
        self.adc_time = adc_time
        self.dac_time = dac_time

class AudioEngine:
    def __init__(self):
        self.cfg = SystemConfig
        self.running = False
        
        # 基础队列 (用于普通监听)
        self.tx_queue = queue.Queue()
        self.rx_queue = queue.Queue()
        self.tx_buffer = np.array([], dtype=np.float32)
        
        # [核心架构升级] 精确测距专用状态
        # 我们不再开关流，而是使用原子变量控制回调的行为
        self.mode_lock = threading.Lock()
        self.in_precision_mode = False
        
        # 测距专用缓冲区 (预分配内存，避免GC卡顿)
        self.precision_tx_data = None
        self.precision_rx_data = None
        self.precision_idx = 0
        self.precision_total = 0
        self.precision_complete_event = threading.Event()
        self.precision_delay_samples = 0
        
        # 历史记录
        self.history_buffer = collections.deque(maxlen=int(self.cfg.SAMPLE_RATE * 5))
        self.history_lock = threading.Lock()
        
        # 线程
        self.rx_worker = threading.Thread(target=self._rx_worker_loop, daemon=True)
        self.tx_worker = threading.Thread(target=self._tx_worker_loop, daemon=True)

    def _get_hardware_config(self):
        system = platform.system()
        if system == 'Windows':
            return 2, 2
        else:
            # Mac: 1 In, 2 Out
            return 1, 2

    def _find_wasapi_devices(self):
        devices = sd.query_devices()
        wasapi_in = None
        wasapi_out = None
        for idx, dev in enumerate(devices):
            try:
                if "WASAPI" not in sd.query_hostapis(dev['hostapi'])['name']: continue
                if "Realtek" in dev['name']:
                    if dev['max_input_channels'] > 0: wasapi_in = idx
                    if dev['max_output_channels'] > 0: wasapi_out = idx
            except: continue
        return (wasapi_in, wasapi_out) if (wasapi_in and wasapi_out) else None

    def start(self):
        if self.running: return
        
        sys_os = platform.system()
        ch_in, ch_out = self._get_hardware_config()
        device = self._find_wasapi_devices() if sys_os == 'Windows' else None
        
        try:
            logger.info(f"Starting Persistent Stream | Ch=({ch_in}, {ch_out})")
            
            # [关键] 建立一个常驻流，永不关闭
            self.stream = sd.Stream(
                samplerate=self.cfg.SAMPLE_RATE,
                channels=(ch_in, ch_out), 
                dtype='float32',
                callback=self._hardware_callback,
                latency='low', # 追求极低延迟
                blocksize=0,   # 让系统决定最佳块大小
                device=device
            )
            self.stream.start()
            self.running = True
            
            if not self.rx_worker.is_alive(): 
                self.rx_worker = threading.Thread(target=self._rx_worker_loop, daemon=True)
                self.rx_worker.start()
            if not self.tx_worker.is_alive():
                self.tx_worker = threading.Thread(target=self._tx_worker_loop, daemon=True)
                self.tx_worker.start()
                
            logger.info("Audio Engine Started (Persistent Mode)")
            
        except Exception as e:
            logger.error(f"Start Failed: {e}")
            self.running = False
            raise e

    def stop(self):
        self.running = False
        if hasattr(self, 'stream'):
            try:
                self.stream.stop()
                self.stream.close()
            except: pass

    def _hardware_callback(self, indata, outdata, frames, time_info, status):
        """
        [核心] 统一回调函数
        在这里根据 self.in_precision_mode 决定是做“普通监听”还是“高精测距”
        """
        if status: pass

        # === 模式 A: 高精度测距模式 (优先级最高) ===
        if self.in_precision_mode:
            # 1. 计算本次要处理的区间
            remain = self.precision_total - self.precision_idx
            if remain <= 0:
                outdata.fill(0)
                # 任务早已结束，等待主线程回收
                return

            n_copy = min(frames, remain)
            
            # 2. 发送 (Tx) logic
            # 从预计算好的 buffer 里直接搬运，速度极快
            chunk_tx = self.precision_tx_data[self.precision_idx : self.precision_idx + n_copy]
            
            # 通道扩展 (Mono -> Stereo)
            if outdata.shape[1] == 2:
                outdata[:n_copy] = np.column_stack((chunk_tx, chunk_tx))
            else:
                outdata[:n_copy] = chunk_tx
            
            # 补零
            if n_copy < frames:
                outdata[n_copy:] = 0

            # 3. 接收 (Rx) logic
            # 直接存入预分配的大数组
            chunk_rx = indata[:n_copy, 0].reshape(-1, 1) # 始终取 Ch0
            self.precision_rx_data[self.precision_idx : self.precision_idx + n_copy] = chunk_rx
            
            # 4. 更新指针
            self.precision_idx += n_copy
            
            # 5. 检查是否完成
            if self.precision_idx >= self.precision_total:
                self.in_precision_mode = False # 自动退出模式
                self.precision_complete_event.set() # 通知主线程
            
            return # 测距模式下，跳过普通监听逻辑

        # === 模式 B: 普通后台监听模式 ===
        
        # Rx: 放入队列供波形显示
        mono_input = indata[:, 0].copy() 
        self.rx_queue.put_nowait(AudioFrame(mono_input, 0, 0))

        # Tx: 播放普通音效 (如果有)
        if len(self.tx_buffer) > 0:
            n_copy = min(len(self.tx_buffer), frames)
            chunk = self.tx_buffer[:n_copy]
            
            if outdata.shape[1] == 2:
                outdata[:n_copy] = np.column_stack((chunk, chunk))
            else:
                outdata[:n_copy] = chunk.reshape(-1, 1)
                
            if n_copy < frames: outdata[n_copy:] = 0
            self.tx_buffer = self.tx_buffer[n_copy:]
        else:
            outdata.fill(0)

    def measure_precision_sequence(self, signal_to_play, delay_seconds, rec_duration_seconds):
        """
        [热切换版] 不关闭流，直接注入任务
        """
        if not self.running or not hasattr(self, 'stream') or not self.stream.active:
            logger.error("Stream not running, cannot measure")
            return np.array([])

        fs = self.cfg.SAMPLE_RATE
        total_samples = int(rec_duration_seconds * fs)
        delay_samples = int(delay_seconds * fs)
        
        # 1. 准备全长 Tx Buffer (包含静音前缀)
        # 这样回调里就不用做任何逻辑判断，只需傻瓜式拷贝，极致高效
        full_tx = np.zeros((total_samples, 1), dtype=np.float32)
        sig_len = len(signal_to_play)
        
        start_idx = delay_samples
        end_idx = start_idx + sig_len
        if end_idx <= total_samples:
            full_tx[start_idx:end_idx, 0] = signal_to_play
        else:
            # 信号太长，截断
            valid = total_samples - start_idx
            if valid > 0:
                full_tx[start_idx:, 0] = signal_to_play[:valid]

        # 2. 准备 Rx Buffer
        full_rx = np.zeros((total_samples, 1), dtype=np.float32)
        
        # 3. 设置原子状态，触发回调切换
        self.precision_tx_data = full_tx
        self.precision_rx_data = full_rx
        self.precision_total = total_samples
        self.precision_idx = 0
        self.precision_complete_event.clear()
        
        # GO! 切换模式
        # 只要这行代码执行，下一个硬件回调就会进入测距逻辑
        self.in_precision_mode = True 
        
        # 4. 等待完成
        # 设置超时防止死锁 (比如流突然断了)
        wait_success = self.precision_complete_event.wait(timeout=rec_duration_seconds + 2.0)
        
        if not wait_success:
            logger.error("Precision Measurement Timeout! (Stream stalled?)")
            self.in_precision_mode = False # 强制复位
            return np.array([])
            
        # 5. 返回结果
        return self.precision_rx_data.flatten()

    def _rx_worker_loop(self):
        while self.running:
            try:
                frame = self.rx_queue.get(timeout=1.0)
                with self.history_lock:
                    self.history_buffer.extend(frame.data)
            except queue.Empty: continue

    def _tx_worker_loop(self):
        while self.running: time.sleep(0.1)

    def play_pulse(self, signal_data):
        self.tx_queue.put(signal_data.astype(np.float32))

    def get_history(self, duration):
        samples = int(duration * self.cfg.SAMPLE_RATE)
        with self.history_lock:
            if len(self.history_buffer) < samples:
                return np.array(self.history_buffer)
            return np.array(list(self.history_buffer)[-samples:])