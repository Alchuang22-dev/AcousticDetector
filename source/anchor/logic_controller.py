# anchor/logic_controller.py
import threading
import time
import numpy as np
import json
from datetime import datetime
import scipy.signal as signal
from common.config import SystemConfig
from common.acoustic_io import AcousticDevice
from common.dsp_utils import SignalProcessor
from common.net_transport import AnchorServer
from common.logger import setup_logger

logger = setup_logger("AnchorCtrl")

class AnchorLogic:
    def __init__(self, event_emitter):
        self.emit = event_emitter
        self.cfg = SystemConfig
        self.running = False
        self.is_connected = False
        
        self.audio = AcousticDevice()
        self.net = AnchorServer(self.cfg.DEFAULT_PORT)
        self.processor = SignalProcessor()
        
        # 动态参数
        self.peak_threshold = 0.3 # 默认阈值 30%
        
        self._regenerate_signal()
        
        self.net.start(on_client_connected=self._on_target_connect)
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.thread.start()

    def _regenerate_signal(self):
        """当频率配置改变时重新生成 Chirp"""
        logger.info(f"Regenerating Chirp: {self.cfg.F_START}-{self.cfg.F_END}Hz, {self.cfg.CHIRP_DURATION}s")
        self.chirp = self.processor.generate_chirp()

    def _on_target_connect(self, conn, addr):
        self.is_connected = True
        logger.info(f"Target Connected {addr}")
        self.emit('status_update', {'connected': True, 'ip': addr[0]})

    def start_ranging(self):
        if not self.is_connected: return False
        self.running = True
        return True

    def stop_ranging(self):
        self.running = False

    def get_health_status(self):
        try:
            devs = self.audio.list_devices()
            has_in = any(d['max_input_channels'] > 0 for d in devs)
            return {
                "audio_ok": has_in,
                "net_port": self.cfg.DEFAULT_PORT
            }
        except Exception as e:
            return {"audio_ok": False}

    def update_config(self, new_cfg):
        """处理前端发来的新配置"""
        try:
            regen_needed = False
            if 'rec_duration' in new_cfg:
                self.cfg.REC_DURATION = float(new_cfg['rec_duration'])
            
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
                
            logger.info("Config updated successfully")
        except Exception as e:
            logger.error(f"Config Update Failed: {e}")

    def _loop(self):
        while True:
            if not self.running or not self.is_connected:
                time.sleep(0.1)
                continue
            
            try:
                # 1. Send Command
                self.net.send_to_target({"cmd": "START_RANGING"})
                
                # 2. Play & Record
                recording = self.audio.play_and_record(self.chirp)
                
                # 3. DSP Processing
                corr = self.processor.calculate_correlation(recording, self.chirp)
                
                # --- 增强的 Peak Finding 逻辑 (支持动态阈值) ---
                # 使用前端设置的 peak_threshold，而不是死板的 0.3
                max_val = np.max(np.abs(corr))
                min_dist = int(self.cfg.SAMPLE_RATE * 0.05)
                
                peaks, _ = signal.find_peaks(np.abs(corr), height=max_val * self.peak_threshold, distance=min_dist)
                
                vis_wave = recording[::50].tolist()
                self.emit('waveform_update', {'data': vis_wave})

                # --- 详细的 Debug 日志 ---
                valid = False
                delta_time_a = 0
                
                if len(peaks) >= 2:
                    sorted_peaks = np.sort(peaks)
                    delta_samples_a = sorted_peaks[1] - sorted_peaks[0]
                    delta_time_a = self.processor.sample_to_time(delta_samples_a)
                    valid = True
                else:
                    # 关键调试信息：告诉用户为什么失败
                    msg = f"Peaks miss. MaxCorr={max_val:.4f}, Threshold={self.peak_threshold}, Found={len(peaks)}"
                    logger.warning(msg)
                    self.emit('result_update', {'valid': False, 'msg': msg})
                
                if not valid:
                    time.sleep(0.2)
                    continue

                # 4. Receive from Target
                target_data = self.net.recv_json(self.net.client_conn)
                
                if target_data and 'delta_t' in target_data:
                    delta_time_b = float(target_data['delta_t'])
                    
                    dist_cm = (self.cfg.SOUND_SPEED / 2.0) * abs(delta_time_a - delta_time_b)
                    
                    res = {
                        'valid': True,
                        'distance': round(dist_cm, 2),
                        'delta_a': round(delta_time_a * 1000, 2),
                        'delta_b': round(delta_time_b * 1000, 2),
                        'timestamp': datetime.now().strftime("%H:%M:%S")
                    }
                    self.emit('result_update', res)
                    self.net.send_to_target(res)
                else:
                    err_msg = target_data.get('error', 'No Data') if target_data else 'Timeout'
                    logger.warning(f"Target error: {err_msg}")
                    self.emit('result_update', {'valid': False, 'msg': f"Target: {err_msg}"})

                time.sleep(0.1) 

            except Exception as e:
                logger.error(f"Loop Error: {e}")
                self.running = False
                self.emit('error', {'msg': str(e)})