# anchor/logic_controller.py
import threading
import time
import numpy as np
import socket
from collections import deque
from datetime import datetime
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
        
        # === 双层滤波架构 (保持不变) ===
        self.raw_history = deque(maxlen=5)
        self.kalman = KalmanFilter(R=2.0, Q=0.5, initial_value=0.0)
        
        self.audio = AudioEngine() 
        self.audio.start()
        
        # 测距有效阈值 (低于此值直接认为 Signal Loss)
        self.peak_threshold = 0.15 
        
        self.state = "INIT_RANGING" 
        
        self._regenerate_signal()
        
        self.net.start(on_client_connected=self._on_target_connect)
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.thread.start()
        
    def _regenerate_signal(self):
        logger.info(f"Regenerating Signals: Anchor[{self.cfg.F_START}-{self.cfg.F_END}] Target[{self.cfg.T_F_START}-{self.cfg.T_F_END}]")
        self.sig_anchor, self.sig_target = self.processor.generate_orthogonal_signals()

    def _on_target_connect(self, conn, addr):
        self.is_connected = True
        logger.info(f"Target Connected {addr}")
        self.emit('status_update', {'connected': True, 'ip': addr[0]})

    def start_ranging(self):
        if not self.is_connected: return False
        self.running = True
        self.kalman = KalmanFilter(R=2.0, Q=0.5, initial_value=0.0)
        self.raw_history.clear()
        return True

    def stop_ranging(self):
        self.running = False

    def get_health_status(self):
        return {"audio_ok": True}

    def update_config(self, new_cfg):
        if 'rec_duration' in new_cfg:
            self.cfg.REC_DURATION = float(new_cfg['rec_duration'])

    def _flush_socket(self):
        if not self.net.client_conn: return
        try:
            self.net.client_conn.settimeout(0.005) 
            while True:
                data = self.net.client_conn.recv(4096)
                if not data: break
        except (socket.timeout, BlockingIOError, OSError):
            pass 
        finally:
            self.net.client_conn.settimeout(None)

    # [新增] 保守的链路状态分析
    def _analyze_link_status(self, distance, signal_quality):
        """
        仅在信号质量极低但依然有效时，才提示可能存在障碍。
        threshold = 0.25 (非常保守，避免误报)
        """
        # 基础阈值：低于 0.25 视为弱信号/遮挡
        # 正常 LOS 信号通常 > 0.4
        check_threshold = 0.25
        
        # 远距离补偿：超过 5米 后，允许信号自然衰减，降低报警门槛
        if distance > 500: 
            check_threshold = 0.20

        if signal_quality < check_threshold:
            return "WEAK/OBSTACLE", False # 状态描述, 是否健康
        return "HEALTHY", True

    def _loop(self):
        logger.info("Anchor Loop Started (Conservative Detection Mode)")
        
        config_synced = False
        consecutive_errors = 0
        
        while True:
            if not self.running or not self.is_connected:
                config_synced = False
                time.sleep(0.1)
                continue
            
            try:
                if self.state == "INIT_RANGING":
                    self._flush_socket()

                    target_delay = self.cfg.TARGET_DELAY
                    
                    if not config_synced:
                        self.net.send_to_target({
                            "cmd": "CONFIG", 
                            "mode": "CHIRP", 
                            "reply_delay": target_delay,
                            "f_start": self.cfg.F_START,
                            "f_end": self.cfg.F_END
                        })
                        config_synced = True
                        time.sleep(0.1) 
                    
                    self.net.send_to_target({"cmd": "START_RANGING"})
                    
                    rec_duration = target_delay + 1.2
                    
                    raw_recording = self.audio.measure_precision_sequence(
                        signal_to_play=self.sig_anchor * 0.8, 
                        delay_seconds=0.0, 
                        rec_duration_seconds=rec_duration
                    )
                    
                    if len(raw_recording) == 0:
                        logger.warning("Audio IO Failed")
                        time.sleep(0.5)
                        continue
                    
                    # 3. DSP 处理
                    idx_a_tx, val_a_tx = self.processor.find_peak(
                        raw_recording, self.sig_anchor, min_delay_sec=0.005
                    )

                    idx_a_rx, val_a_rx = self.processor.find_peak(
                        raw_recording, self.sig_target, min_delay_sec=target_delay + 0.005
                    )

                    # 可视化 (30% 采样率)
                    if np.random.rand() < 0.3:
                        vis_wave = raw_recording[::100].tolist() 
                        self.emit('waveform_update', {'data': vis_wave})
                        
                        q_report = self.processor.analyze_signal_quality(raw_recording, self.cfg.SAMPLE_RATE)
                        if len(q_report) > 0:
                            s_step = max(1, len(q_report['spectrum_mag']) // 100)
                            self.emit('spectrum_update', {
                                'freqs': q_report['freqs'][::s_step].tolist(),
                                'mags': q_report['spectrum_mag'][::s_step].tolist()
                            })

                    target_data = None
                    try:
                        self.net.client_conn.settimeout(1.5) 
                        target_data = self.net.recv_json(self.net.client_conn)
                        self.net.client_conn.settimeout(None)
                    except Exception: pass

                    # 5. 计算逻辑 (完全保持原状)
                    if idx_a_tx is not None and idx_a_rx is not None and \
                       target_data and 'delta_t' in target_data:
                        
                        delta_time_a = self.processor.sample_to_time(idx_a_rx - idx_a_tx)
                        delta_time_b = float(target_data['delta_t'])
                        
                        raw_dist = (self.cfg.SOUND_SPEED / 2.0) * (delta_time_a - delta_time_b)
                        raw_dist -= self.cfg.DISTANCE_OFFSET_CM
                        
                        if 0 <= raw_dist <= 3000:
                            # 滤波
                            self.raw_history.append(raw_dist)
                            if len(self.raw_history) >= 3:
                                median_dist = np.median(self.raw_history)
                            else:
                                median_dist = raw_dist
                            
                            filtered_dist = self.kalman.filter(median_dist)
                            consecutive_errors = 0
                            
                            # === [新增] 仅生成状态标签，不干扰数据 ===
                            status_str, is_healthy = self._analyze_link_status(filtered_dist, val_a_rx)
                            
                            if not is_healthy:
                                # 仅打印一次警告，防止刷屏
                                logger.info(f"Link Warning: {status_str} (Qual={val_a_rx:.2f})")

                            logger.info(f"TWR: Raw={raw_dist:.1f} -> Med={median_dist:.1f} -> Filt={filtered_dist:.1f}")
                            
                            res = {
                                'valid': True,
                                'distance': round(filtered_dist, 2),
                                'raw_dist': round(raw_dist, 2),
                                'med_dist': round(median_dist, 2),
                                'delta_a': round(delta_time_a * 1000, 2),   
                                'delta_b': round(delta_time_b * 1000, 2),   
                                'ts_info': f"Sim:{val_a_tx:.2f}/{val_a_rx:.2f}",
                                # 将状态传给前端，由前端决定是否变红
                                'status': status_str,
                                'timestamp': datetime.now().strftime("%H:%M:%S") 
                            }
                            self.emit('result_update', res)
                            self.net.send_to_target(res)
                        else:
                            logger.warning(f"Reject Outlier: {raw_dist:.1f}cm")
                            consecutive_errors += 1
                            self.emit('result_update', {'valid': False, 'msg': 'Outlier'})

                    else:
                        consecutive_errors += 1
                        msg = "Low Signal" if (idx_a_rx is None) else "Net Loss"
                        if consecutive_errors % 5 == 0:
                            logger.warning(f"Ranging Failed: {msg}")
                        self.emit('result_update', {'valid': False, 'msg': msg})

                    if consecutive_errors > 5:
                        self.kalman = KalmanFilter(R=2.0, Q=0.5, initial_value=0.0)
                        self.raw_history.clear()
                        consecutive_errors = 0

                elif self.state == "TRACKING":
                    pass

                time.sleep(0.01)

            except Exception as e:
                logger.error(f"Loop Error: {e}")
                time.sleep(1.0)