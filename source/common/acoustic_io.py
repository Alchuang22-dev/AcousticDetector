# common/acoustic_io.py
import sounddevice as sd
import numpy as np
import time
from .config import SystemConfig
from .logger import setup_logger

logger = setup_logger("AcousticIO")

class AcousticDevice:
    def __init__(self):
        self.sample_rate = SystemConfig.SAMPLE_RATE
        # 默认使用系统默认设备
        self.device_in = None
        self.device_out = None

    def list_devices(self):
        """返回设备列表，用于 UI 显示"""
        return sd.query_devices()

    def set_devices(self, dev_in_idx, dev_out_idx):
        self.device_in = dev_in_idx
        self.device_out = dev_out_idx
        logger.info(f"Audio devices set: In={dev_in_idx}, Out={dev_out_idx}")

    def play_and_record(self, signal_to_play, rec_duration=None):
        """
        核心原子操作：同时播放并录音 (阻塞模式)
        
        :param signal_to_play: 要播放的 numpy 数组
        :param rec_duration: 录音时长 (秒)。如果为 None，则默认为 SystemConfig.REC_DURATION
        """
        if rec_duration is None:
            rec_duration = SystemConfig.REC_DURATION
            
        # 补零：如果信号比录音时间短，后面补静音
        total_samples = int(self.sample_rate * rec_duration)
        if len(signal_to_play) < total_samples:
            padding = np.zeros(total_samples - len(signal_to_play))
            out_data = np.concatenate([signal_to_play, padding])
        else:
            out_data = signal_to_play[:total_samples]

        try:
            # sd.playrec 是同步还是异步取决于 blocking 参数。
            # 为了保证时序简单，我们这里使用 sd.playrec 并配合 sd.wait() 实现阻塞。
            # 这确保了 "发" 和 "收" 在物理层是严格对齐的。
            logger.debug("Start play_and_record...")
            
            recording = sd.playrec(
                out_data, 
                samplerate=self.sample_rate, 
                channels=1, 
                dtype='float64',
                device=(self.device_in, self.device_out)
            )
            sd.wait() # 等待硬件完成
            logger.debug("Audio I/O complete.")
            
            return recording.flatten()
            
        except Exception as e:
            logger.error(f"Audio Hardware Error: {e}")
            return np.zeros(total_samples) # 返回静音以防崩溃