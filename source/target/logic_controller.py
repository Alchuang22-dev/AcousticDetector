# target/logic_controller.py
import threading
import time
import numpy as np
import scipy.signal as signal  # 引入 signal 以支持手动 find_peaks
from datetime import datetime
from common.config import SystemConfig
from common.acoustic_io import AcousticDevice
from common.dsp_utils import SignalProcessor
from common.net_transport import TargetClient
from common.logger import setup_logger

logger = setup_logger("TargetCtrl")

class TargetLogic:
    def __init__(self, event_emitter):
        self.emit = event_emitter
        self.cfg = SystemConfig
        self.running = False
        self.is_connected = False
        
        self.audio = AcousticDevice()
        self.net = TargetClient()
        self.processor = SignalProcessor()
        
        # 动态参数
        self.peak_threshold = 0.2  # Target 端默认阈值稍微低一点，因为环境可能更嘈杂
        
        self._regenerate_signal()
        
        self.thread = None

    def _regenerate_signal(self):
        """重新生成 Chirp 信号"""
        logger.info(f"Regenerating Chirp: {self.cfg.F_START}-{self.cfg.F_END}Hz")
        self.chirp = self.processor.generate_chirp()

    def connect_to_anchor(self, ip):
        # [Fix] 去除空格
        ip = ip.strip()
        if ip.startswith("http://"): ip = ip.replace("http://", "")
            
        if self.net.connect(ip, self.cfg.DEFAULT_PORT):
            self.is_connected = True
            self.running = True
            if self.thread is None or not self.thread.is_alive():
                self.thread = threading.Thread(target=self._loop, daemon=True)
                self.thread.start()
            logger.info(f"Connected to Anchor at {ip}")
            return True
        return False

    def disconnect(self):
        self.running = False
        self.is_connected = False
        if self.net.sock:
            self.net.sock.close()
        logger.info("Disconnected from Anchor")

    def get_health_status(self):
        try:
            devs = self.audio.list_devices()
            has_in = any(d['max_input_channels'] > 0 for d in devs)
            has_out = any(d['max_output_channels'] > 0 for d in devs)
            return {
                "audio_ok": has_in and has_out,
                "device_count": len(devs),
                "delay_setting": self.cfg.TARGET_DELAY
            }
        except Exception as e:
            return {"audio_ok": False, "error": str(e)}

    def update_config(self, new_cfg):
        try:
            regen_needed = False
            if 'target_delay' in new_cfg:
                self.cfg.TARGET_DELAY = float(new_cfg['target_delay'])
            
            if 'peak_threshold' in new_cfg:
                self.peak_threshold = float(new_cfg['peak_threshold'])
                logger.info(f"Threshold set to {self.peak_threshold}")

            if 'f_start' in new_cfg:
                self.cfg.F_START = float(new_cfg['f_start'])
                regen_needed = True
            
            if 'f_end' in new_cfg:
                self.cfg.F_END = float(new_cfg['f_end'])
                regen_needed = True

            if regen_needed:
                self._regenerate_signal()
                
            logger.info(f"Config updated: {new_cfg}")
        except Exception as e:
            logger.error(f"Config Update Failed: {e}")

    def _loop(self):
        """Target 主循环"""
        logger.info("Target Loop Started")
        
        while self.running and self.is_connected:
            try:
                msg = self.net.recv_from_anchor()
                if not msg: 
                    logger.warning("Connection lost")
                    self.is_connected = False
                    self.emit('status_update', {'connected': False})
                    break

                if msg.get('cmd') == 'START_RANGING':
                    # 1. 构造含静音的发射信号
                    delay_samples = int(self.cfg.SAMPLE_RATE * self.cfg.TARGET_DELAY)
                    silence = np.zeros(delay_samples)
                    emission_signal = np.concatenate([silence, self.chirp])
                    
                    # 2. 录音时长 = 延迟 + Chirp时长 + 额外余量
                    rec_len = self.cfg.TARGET_DELAY + self.cfg.REC_DURATION
                    recording = self.audio.play_and_record(emission_signal, rec_duration=rec_len)
                    
                    # 3. 信号处理
                    corr = self.processor.calculate_correlation(recording, self.chirp)
                    
                    # [手动 Peak Finding] 使用动态阈值
                    max_val = np.max(np.abs(corr))
                    min_dist = int(self.cfg.SAMPLE_RATE * 0.05)
                    
                    peaks, _ = signal.find_peaks(np.abs(corr), height=max_val * self.peak_threshold, distance=min_dist)
                    
                    vis_wave = recording[::50].tolist()
                    self.emit('waveform_update', {'data': vis_wave})
                    
                    if len(peaks) >= 2:
                        sorted_peaks = np.sort(peaks)
                        # t_B1 (Anchor), t_B3 (Self)
                        delta_samples = sorted_peaks[1] - sorted_peaks[0]
                        delta_time = self.processor.sample_to_time(delta_samples)
                        
                        self.net.send_to_anchor({'delta_t': delta_time})
                        self.emit('debug_log', {'msg': f'Processed: ΔTb={delta_time*1000:.2f}ms'})
                    else:
                        msg = f"Peaks miss. Max={max_val:.3f} Thresh={self.peak_threshold} Found={len(peaks)}"
                        logger.warning(msg)
                        self.emit('debug_log', {'msg': msg})
                        self.net.send_to_anchor({'error': 'peaks_missing'})

                elif 'distance' in msg:
                    res = msg
                    res['timestamp'] = datetime.now().strftime("%H:%M:%S")
                    self.emit('result_update', res)

            except Exception as e:
                logger.error(f"Target Loop Error: {e}")
                self.is_connected = False
                self.emit('status_update', {'connected': False})
                break