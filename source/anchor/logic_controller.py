# anchor/logic_controller.py
import threading
import time
import numpy as np
import json
from datetime import datetime
import scipy.signal as signal
from common.config import SystemConfig
from common.dsp_utils import SignalProcessor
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
        
        # 启动全双工音频引擎 (常开，热启动)
        self.audio = AudioEngine() 
        self.audio.start()
        
        # 动态参数
        self.peak_threshold = 0.1 # 调低阈值以适应高频衰减
        
        # [Fix] 状态机与变量初始化
        self.state = "INIT_RANGING" 
        self.last_dist = 0.0
        
        self._regenerate_signal()
        
        self.net.start(on_client_connected=self._on_target_connect)
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.thread.start()
        
    def _regenerate_signal(self):
        """当频率配置改变时，重新生成所有相关信号"""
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
        """[Fix] 补回缺失的健康检查方法"""
        try:
            return {
                "audio_ok": self.audio.running,
                "net_port": self.cfg.DEFAULT_PORT
            }
        except Exception as e:
            logger.error(f"Health Check Error: {e}")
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
        """Anchor 主循环 (标准 TWR + 频分复用 + 调试日志)"""
        logger.info("Anchor Loop Started (TWR Mode)")
        
        while True:
            if not self.running or not self.is_connected:
                time.sleep(0.1)
                continue
            
            try:
                if self.state == "INIT_RANGING":
                    # 1. 协商配置
                    target_delay = self.cfg.TARGET_DELAY 
                    
                    self.net.send_to_target({
                        "cmd": "CONFIG", 
                        "mode": "CHIRP", 
                        "reply_delay": target_delay,
                        "f_start": self.cfg.F_START,
                        "f_end": self.cfg.F_END
                    })
                    time.sleep(0.05) # 防粘包
                    
                    # 2. 发送开始指令
                    self.net.send_to_target({"cmd": "START_RANGING"})
                    
                    # 3. 播放 Anchor 信号 (低频段)
                    self.audio.play_pulse(self.sig_anchor * 0.8) # 适当提高 Anchor 音量
                    
                    # 4. 等待录音
                    # 时长 = target_delay + 信号时长 + 传播余量
                    wait_time = target_delay + 0.3
                    time.sleep(wait_time)
                    
                    # 5. 获取录音
                    raw_recording = self.audio.get_history(duration=wait_time + 0.2)
                    
                    # === DSP: 提取 Anchor 端的 2 个时间戳 ===
                    
                    # A. 寻找 Self (Anchor频段: T_A_Tx)
                    rec_self_band = self.processor.apply_filter(raw_recording, mode='anchor')
                    idx_a_tx, amp_a_tx = self.processor.find_peak(rec_self_band, self.sig_anchor, min_delay_sec=0.01)

                    # B. 寻找 Target (Target频段: T_A_Rx)
                    rec_target_band = self.processor.apply_filter(raw_recording, mode='target')
                    idx_a_rx, amp_a_rx = self.processor.find_peak(rec_target_band, self.sig_target, min_delay_sec=target_delay-0.1)

                    # [Debug Log] 打印信号强度，方便调试
                    logger.info(f"[DSP Debug] SelfAmp={amp_a_tx:.3f} RemAmp={amp_a_rx:.3f} (Thresh={self.peak_threshold})")

                    # 阈值判断
                    if amp_a_tx < self.peak_threshold: idx_a_tx = None
                    if amp_a_rx < self.peak_threshold: idx_a_rx = None

                    # 6. 推送可视化数据
                    vis_wave = raw_recording[::50].tolist() 
                    self.emit('waveform_update', {'data': vis_wave})

                    # 频谱图
                    q_report = self.processor.analyze_signal_quality(raw_recording, self.cfg.SAMPLE_RATE)
                    s_step = max(1, len(q_report['spectrum_mag']) // 200)
                    self.emit('spectrum_update', {
                        'freqs': q_report['freqs'][::s_step].tolist(),
                        'mags': q_report['spectrum_mag'][::s_step].tolist()
                    })

                    # 7. 等待 Target 数据 (Delta B)
                    target_data = None
                    try:
                        self.net.client_conn.settimeout(2.0)
                        target_data = self.net.recv_json(self.net.client_conn)
                        self.net.client_conn.settimeout(None)
                    except Exception as e:
                        logger.warning(f"Target Timeout: {e}")

                    # 8. 最终计算
                    if idx_a_tx is not None and idx_a_rx is not None and \
                       target_data and 'delta_t' in target_data:
                        
                        # Delta A = T_Rx - T_Tx (Anchor侧声学持有时间)
                        delta_samples_a = idx_a_rx - idx_a_tx
                        delta_time_a = self.processor.sample_to_time(delta_samples_a)
                        
                        # Delta B (Target侧声学持有时间)
                        delta_time_b = float(target_data['delta_t'])
                        
                        # TWR 公式: TOF = (Delta_A - Delta_B) / 2
                        tof = (delta_time_a - delta_time_b) / 2.0
                        dist_cm = self.cfg.SOUND_SPEED * tof
                        
                        # 微调校准
                        dist_cm -= self.cfg.DISTANCE_OFFSET_CM 
                        if dist_cm < 0: dist_cm = 0
                        
                        logger.info(f"TWR: ΔTa={delta_time_a*1000:.1f}ms ΔTb={delta_time_b*1000:.1f}ms -> Dist={dist_cm:.1f}cm")
                        
                        res = {
                            'valid': True,
                            'distance': round(dist_cm, 2),
                            'delta_a': round(delta_time_a * 1000, 2),
                            'delta_b': round(delta_time_b * 1000, 2),
                            'ts_info': f"Amp:{amp_a_tx:.2f}/{amp_a_rx:.2f}", 
                            'timestamp': datetime.now().strftime("%H:%M:%S")
                        }
                        self.emit('result_update', res)
                        self.net.send_to_target(res)
                        
                        self.last_dist = dist_cm
                    else:
                        logger.warning("Ranging Failed: Signal Weak or Missed")
                        self.emit('result_update', {'valid': False, 'msg': 'Signal Low'})

                elif self.state == "TRACKING":
                    pass

                # 循环间隔 (可根据需要缩短)
                time.sleep(0.5) 

            except Exception as e:
                logger.error(f"Loop Error: {e}")
                import traceback
                traceback.print_exc()
                time.sleep(1.0)