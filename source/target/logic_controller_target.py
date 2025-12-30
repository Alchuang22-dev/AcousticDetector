# target/logic_controller.py
import threading
import time
import numpy as np
from common.config import SystemConfig
from common.acoustic_io import AudioEngine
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
        
        self.net = TargetClient()
        self.processor = SignalProcessor()
        
        self.audio = AudioEngine()
        self.audio.start()
        
        # 强制频率分离
        self.cfg.T_F_START = 4500.0
        self.cfg.T_F_END = 6500.0
        
        self._regenerate_signal()
        self.reply_delay = 0.3 
        self.peak_threshold = 0.15 
        self.thread = None

    def connect_to_anchor(self, ip):
        if self.net.connect(ip, self.cfg.DEFAULT_PORT):
            self.is_connected = True
            self.running = True
            if self.thread is None or not self.thread.is_alive():
                self.thread = threading.Thread(target=self._loop, daemon=True)
                self.thread.start()
            logger.info(f"Connected to {ip}")
            return True
        return False

    def disconnect(self):
        self.running = False
        self.is_connected = False
        if self.net.sock: self.net.sock.close()

    def get_health_status(self): return {"audio_ok": True}
    
    def update_config(self, new_cfg):
        if 'target_delay' in new_cfg: self.reply_delay = float(new_cfg['target_delay'])

    def _regenerate_signal(self):
        self.processor = SignalProcessor()
        self.sig_anchor, self.sig_target = self.processor.generate_orthogonal_signals()

    def _loop(self):
        logger.info("Target Loop Started (Fast & Stable Mode)")
        
        while self.running and self.is_connected:
            try:
                msg = self.net.recv_from_anchor()
                if not msg: 
                    self.is_connected = False
                    break

                if msg.get('cmd') == 'CONFIG':
                    if 'reply_delay' in msg: self.reply_delay = float(msg['reply_delay'])
                    if 'f_start' in msg: 
                        self.cfg.F_START = float(msg['f_start'])
                        self._regenerate_signal()
                    logger.info(f"Config Synced: Delay={self.reply_delay}")
                    continue

                if msg.get('cmd') == 'START_RANGING':
                    # [优化] 压缩录音窗口
                    # 录音需要覆盖：Wait(delay) + Chirp(0.1) + Margin(0.3)
                    # 0.3 + 0.1 + 0.3 = 0.7s (相比 1.2s 大幅缩短)
                    rec_duration = self.reply_delay + 0.4
                    
                    # 执行原子化测距 (0.8 高功率)
                    raw_recording = self.audio.measure_precision_sequence(
                        signal_to_play=self.sig_target * 0.8,
                        delay_seconds=self.reply_delay,
                        rec_duration_seconds=rec_duration
                    )
                    
                    if len(raw_recording) == 0: continue
                    
                    # === DSP 处理 ===
                    
                    # 1. 找 Anchor (Rx) - 5ms 盲区
                    idx_rx, val_rx = self.processor.find_peak(
                        raw_recording, 
                        self.sig_anchor, 
                        min_delay_sec=0.005
                    )

                    # 2. 找 Self (Tx) - 盲区为 reply_delay + 5ms
                    idx_tx, val_tx = self.processor.find_peak(
                        raw_recording, 
                        self.sig_target, 
                        min_delay_sec=self.reply_delay + 0.005
                    )

                    if idx_rx is not None and idx_tx is not None:
                        delta_samples = idx_tx - idx_rx
                        delta_time_b = self.processor.sample_to_time(delta_samples)
                        
                        # 简单的时序倒挂检查
                        if delta_time_b > -0.01:
                            self.net.send_to_anchor({'delta_t': delta_time_b})
                        else:
                            self.net.send_to_anchor({'error': 'timing_inversion'})
                    else:
                        self.net.send_to_anchor({'error': 'signal_loss'})

                    # UI 降频更新
                    if np.random.rand() < 0.1: 
                        q = self.processor.analyze_signal_quality(raw_recording, self.cfg.SAMPLE_RATE)
                        if q:
                            s = max(1, len(q['spectrum_mag']) // 80)
                            self.emit('spectrum_update', {
                                'freqs': q['freqs'][::s].tolist(),
                                'mags': q['spectrum_mag'][::s].tolist()
                            })

                elif 'distance' in msg:
                    self.emit('result_update', msg)

            except Exception as e:
                logger.error(f"Error: {e}")
                self.is_connected = False
                break