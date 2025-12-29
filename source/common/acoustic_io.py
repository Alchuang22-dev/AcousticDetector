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
        
        self.tx_queue = queue.Queue()
        self.rx_queue = queue.Queue()
        
        # [Fix] 发送缓冲区，用于处理跨帧的长信号
        self.tx_buffer = np.array([], dtype=np.float32)
        
        self.rx_worker = threading.Thread(target=self._rx_worker_loop, daemon=True)
        self.tx_worker = threading.Thread(target=self._tx_worker_loop, daemon=True)
        
        self.history_buffer = collections.deque(maxlen=int(self.cfg.SAMPLE_RATE * 5))
        self.history_lock = threading.Lock()
        
        # Debug 统计
        self.last_log_time = time.time()
        self.debug_frame_count = 0

    def _find_wasapi_devices(self):
        devices = sd.query_devices()
        wasapi_in = None
        wasapi_out = None
        
        logger.info("Scanning for Realtek WASAPI devices...")
        for idx, dev in enumerate(devices):
            hostapi_name = sd.query_hostapis(dev['hostapi'])['name']
            if "WASAPI" not in hostapi_name: continue
            
            if "Realtek" in dev['name'] and dev['max_input_channels'] > 0:
                wasapi_in = idx
                logger.info(f"  -> Found INPUT: '{dev['name']}' (ID {idx})")
            if "Realtek" in dev['name'] and dev['max_output_channels'] > 0:
                wasapi_out = idx
                logger.info(f"  -> Found OUTPUT: '{dev['name']}' (ID {idx})")
        
        return (wasapi_in, wasapi_out) if (wasapi_in is not None and wasapi_out is not None) else None

    def start(self):
        if self.running: return
        
        current_os = platform.system()
        target_device = None
        
        if current_os == 'Windows':
            found_ids = self._find_wasapi_devices()
            if found_ids:
                target_device = found_ids
                logger.info(f"[AudioConfig] Auto-selected WASAPI: IN={target_device[0]}, OUT={target_device[1]}")
            else:
                logger.warning("[AudioConfig] Auto-detection failed. Using default.")
        
        try:
            # 强制立体声 (channels=2) 以兼容 WASAPI
            self.stream = sd.Stream(
                samplerate=self.cfg.SAMPLE_RATE,
                channels=2, 
                dtype='float32',
                callback=self._hardware_callback,
                latency='low',
                device=target_device
            )
            self.stream.start()
            self.running = True
            
            self.rx_worker.start()
            self.tx_worker.start()
            logger.info("Audio Engine Started (Stereo Mode + TX Buffering)")
            
        except Exception as e:
            logger.error(f"Failed to start Audio Stream: {e}")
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
        核心回调：处理双声道 IO 和 发送缓冲
        """
        if status and "Underflow" not in str(status):
            print(f"[AudioHW] Status: {status}")

        # --- 1. 录音处理 (Rx) ---
        # 只取左声道
        mono_input = indata[:, 0].copy() 
        rx_frame = AudioFrame(mono_input, time_info.inputBufferAdcTime, time_info.outputBufferDacTime)
        self.rx_queue.put_nowait(rx_frame)

        # --- 2. 播放处理 (Tx) ---
        # 逻辑：如果当前 buffer 空了，从队列取新的；然后切片填入 outdata
        
        # A. 尝试补充数据
        if len(self.tx_buffer) == 0:
            try:
                new_data = self.tx_queue.get_nowait()
                # 扁平化并转为 float32
                self.tx_buffer = new_data.flatten().astype(np.float32)
                # Debug: 打印一次信号发射日志
                if len(self.tx_buffer) > 0:
                    peak = np.max(np.abs(self.tx_buffer))
                    print(f"[AudioHW] Loaded Pulse: len={len(self.tx_buffer)}, max_amp={peak:.4f}")
            except queue.Empty:
                pass
        
        # B. 填充输出 buffer
        if len(self.tx_buffer) > 0:
            # 有数据要播
            n_copy = min(len(self.tx_buffer), frames)
            current_chunk = self.tx_buffer[:n_copy]
            
            # 双声道复制
            outdata[:n_copy] = np.column_stack((current_chunk, current_chunk))
            
            # 如果不够填满一帧，后面补零
            if n_copy < frames:
                outdata[n_copy:] = 0
            
            # 移除已播放的数据 (关键修复！)
            self.tx_buffer = self.tx_buffer[n_copy:]
            
        else:
            # 没数据，播静音
            outdata.fill(0)

        # --- 3. 实时心跳日志 (每1秒打印一次) ---
        self.debug_frame_count += frames
        if time.time() - self.last_log_time > 1.0:
            # 计算瞬时 RMS (仅供 Debug)
            in_rms = np.sqrt(np.mean(mono_input**2))
            out_rms = np.sqrt(np.mean(outdata[:, 0]**2)) if len(self.tx_buffer) > 0 else 0
            
            # print(f"[AudioHW Monitor] In-RMS: {in_rms:.4f} | Out-Active: {'YES' if out_rms > 0 else 'NO'}")
            
            self.last_log_time = time.time()
            self.debug_frame_count = 0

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
        # 放入队列
        self.tx_queue.put(signal_data.astype(np.float32))
        logger.info(f"Queueing Pulse Signal (len={len(signal_data)})")

    def get_history(self, duration):
        samples = int(duration * self.cfg.SAMPLE_RATE)
        with self.history_lock:
            if len(self.history_buffer) < samples:
                return np.array(self.history_buffer)
            return np.array(list(self.history_buffer)[-samples:])
        
    def measure_precision_sequence(self, signal_to_play, delay_seconds, rec_duration_seconds):
        fs = self.cfg.SAMPLE_RATE
        total_samples = int(rec_duration_seconds * fs)
        delay_samples = int(delay_seconds * fs)
        
        recording = np.zeros((total_samples, 1), dtype=np.float32)
        signal_len = len(signal_to_play)
        signal_to_play = signal_to_play.reshape(-1, 1) # 确保维度正确
        
        current_idx = 0
        played_flag = False
        
        # 预填充静音，防止 underrun
        silent_chunk = np.zeros((1024, 1), dtype=np.float32)

        try:
            # 开启全双工流
            with sd.Stream(channels=1, samplerate=fs, dtype='float32', blocksize=1024) as stream:
                while current_idx < total_samples:
                    # 计算本次块大小
                    n_frames = min(1024, total_samples - current_idx)
                    
                    # === 关键：手动构造输出块 ===
                    # 默认输出静音
                    out_chunk = np.zeros((n_frames, 1), dtype=np.float32)
                    
                    # 检查是否应该播放声音
                    # 逻辑：如果当前时间窗与 [播放开始, 播放结束] 有重叠
                    play_start = delay_samples
                    play_end = delay_samples + signal_len
                    
                    # 当前块的范围
                    now_start = current_idx
                    now_end = current_idx + n_frames
                    
                    # 计算重叠部分
                    overlap_start = max(play_start, now_start)
                    overlap_end = min(play_end, now_end)
                    
                    if overlap_end > overlap_start:
                        # 有重叠，填入信号数据
                        sig_s = overlap_start - play_start
                        sig_e = overlap_end - play_start
                        
                        out_s = overlap_start - now_start
                        out_e = overlap_end - now_start
                        
                        out_chunk[out_s:out_e] = signal_to_play[sig_s:sig_e]
                        played_flag = True

                    # === 全双工同步读写 ===
                    # write 和 read 在同一个循环里调用，保证了输入输出的时间轴是锁定的
                    stream.write(out_chunk) 
                    in_data, _ = stream.read(n_frames)
                    
                    # 保存录音
                    recording[current_idx : current_idx + n_frames] = in_data
                    current_idx += n_frames

            return recording.flatten()
            
        except Exception as e:
            logger.error(f"Sync Loop Error: {e}")
            return np.array([])