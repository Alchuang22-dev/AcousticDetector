# anchor/logic_controller.py
import threading
import time
import numpy as np
import json
from datetime import datetime
import scipy.signal as signal
from common.config import SystemConfig
from common.dsp_utils import SignalProcessor, KalmanFilter
from common.net_transport import AnchorServer
from common.logger import setup_logger
from common.acoustic_io import AudioEngine

logger = setup_logger("AnchorCtrl")

class AnchorLogic:
    def __init__(self, event_emitter):
        self.emit = event_emitter
        self.cfg = SystemConfig
        self.running = False
        self.is_connected = False
        
        self.net = AnchorServer(self.cfg.DEFAULT_PORT)
        self.processor = SignalProcessor()
        
        # 滤波器: R越大越平滑(抗跳变)，Q越大反应越快
        self.kalman = KalmanFilter(R=10.0, Q=0.5, initial_value=0.0)
        
        self.audio = AudioEngine() 
        self.audio.start()
        
        # [NCC 阈值] 0.3 表示 30% 的波形相似度，足够过滤噪音
        self.peak_threshold = 0.15 
        
        self.state = "INIT_RANGING" 
        self.last_dist = 0.0
        
        self._regenerate_signal()
        
        self.net.start(on_client_connected=self._on_target_connect)
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.thread.start()
        
    def _regenerate_signal(self):
        logger.info(f"Regenerating Signals: {self.cfg.F_START}-{self.cfg.F_END}Hz")
        self.sig_anchor, self.sig_target = self.processor.generate_orthogonal_signals()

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
            return {"audio_ok": True, "net_port": self.cfg.DEFAULT_PORT}
        except Exception: return {"audio_ok": False}

    def update_config(self, new_cfg):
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
        logger.info("Anchor Loop Started (Precision Stream Mode)")
        
        while True:
            if not self.running or not self.is_connected:
                time.sleep(0.1)
                continue
            
            try:
                if self.state == "INIT_RANGING":
                    # 1. 协商与发令
                    target_delay = self.cfg.TARGET_DELAY 
                    
                    self.net.send_to_target({
                        "cmd": "CONFIG", 
                        "mode": "CHIRP", 
                        "reply_delay": target_delay,
                        "f_start": self.cfg.F_START,
                        "f_end": self.cfg.F_END
                    })
                    time.sleep(0.05)
                    self.net.send_to_target({"cmd": "START_RANGING"})
                    
                    # 2. [关键更改] 执行原子化测距 (Stream Counting)
                    # Anchor 是发起者，所以 delay=0 (立即播放)
                    # 录音时长 = Target反应延迟 + 信号长 + 冗余
                    rec_duration = target_delay + 2.0
                    
                    # 使用低音量防止削波 (NCC 对低音量很鲁棒)
                    raw_recording = self.audio.measure_precision_sequence(
                        signal_to_play=self.sig_anchor * 0.3, 
                        delay_seconds=0.0, 
                        rec_duration_seconds=rec_duration
                    )
                    
                    if len(raw_recording) == 0:
                        logger.warning("Audio IO Failed")
                        time.sleep(1.0)
                        continue
                    
                    # === 3. DSP: 提取 2 个时间戳 ===
                    
                    # A. 寻找 Self (T_A_Tx)
                    # 既然我们是 delay=0 播放，Anchor 信号应该就在录音开头 (加上硬件延迟)
                    idx_a_tx, val_a_tx = self.processor.find_peak(
                        raw_recording, 
                        self.sig_anchor, 
                        min_delay_sec=0
                    )

                    # B. 寻找 Target (T_A_Rx)
                    # Target 信号应该在 target_delay 之后到达
                    idx_a_rx, val_a_rx = self.processor.find_peak(
                        raw_recording, 
                        self.sig_target, 
                        min_delay_sec=target_delay - 0.1
                    )

                    # [Debug] 打印相似度 (0.0 - 1.0)
                    logger.info(f"[DSP] SelfSim={val_a_tx:.2f} RemSim={val_a_rx:.2f}")

                    if val_a_tx < self.peak_threshold: idx_a_tx = None
                    if val_a_rx < self.peak_threshold: idx_a_rx = None

                    # 4. 可视化 (降低频率)
                    if np.random.rand() < 0.3:
                        vis_wave = raw_recording[::100].tolist() 
                        self.emit('waveform_update', {'data': vis_wave})
                        
                        q_rep = self.processor.analyze_signal_quality(raw_recording, self.cfg.SAMPLE_RATE)
                        s_step = max(1, len(q_rep['spectrum_mag']) // 100)
                        self.emit('spectrum_update', {
                            'freqs': q_rep['freqs'][::s_step].tolist(),
                            'mags': q_rep['spectrum_mag'][::s_step].tolist()
                        })

                    # 5. 等待 Target 数据
                    target_data = None
                    try:
                        self.net.client_conn.settimeout(2.0)
                        target_data = self.net.recv_json(self.net.client_conn)
                        self.net.client_conn.settimeout(None)
                    except Exception: pass

                    # 6. 最终计算
                    if idx_a_tx is not None and idx_a_rx is not None and \
                       target_data and 'delta_t' in target_data:
                        
                        delta_samples_a = idx_a_rx - idx_a_tx
                        delta_time_a = self.processor.sample_to_time(delta_samples_a)
                        delta_time_b = float(target_data['delta_t'])
                        
                        raw_dist = (self.cfg.SOUND_SPEED / 2.0) * (delta_time_a - delta_time_b)
                        raw_dist -= self.cfg.DISTANCE_OFFSET_CM
                        if raw_dist < 0: raw_dist = 0
                        
                        # 卡尔曼滤波
                        filtered_dist = self.kalman.filter(raw_dist)
                        
                        logger.info(f"TWR: Raw={raw_dist:.1f}cm -> Filtered={filtered_dist:.1f}cm")
                        
                        res = {
                            'valid': True,
                            'distance': round(filtered_dist, 2),
                            'delta_a': round(delta_time_a * 1000, 2),
                            'delta_b': round(delta_time_b * 1000, 2),
                            'ts_info': f"Sim:{val_a_tx:.2f}/{val_a_rx:.2f}",
                            'timestamp': datetime.now().strftime("%H:%M:%S")
                        }
                        self.emit('result_update', res)
                        self.net.send_to_target(res)
                    else:
                        logger.warning("Ranging Failed: Low Similarity")
                        self.emit('result_update', {'valid': False, 'msg': 'Low Signal'})

                elif self.state == "TRACKING":
                    pass

                time.sleep(0.5) 

            except Exception as e:
                logger.error(f"Loop Error: {e}")
                time.sleep(1.0)