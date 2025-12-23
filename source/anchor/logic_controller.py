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
        self.peak_threshold = 0.3 # 默认阈值 30%
        
        self._regenerate_signal()
        
        self.net.start(on_client_connected=self._on_target_connect)
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.thread.start()
        
        # 生成正交信号
        self.sig_anchor, self.sig_target = self.processor.generate_orthogonal_signals()
        
        # 状态机
        self.state = "INIT_RANGING" # INIT_RANGING -> TRACKING
        self.last_dist = 0.0
        self.target_slot_delay = 0.1 # 动态调整的 Slot 时间

    def _regenerate_signal(self):
        """[Fix] 当频率配置改变时，重新生成所有相关信号"""
        logger.info(f"Regenerating Signals: {self.cfg.F_START}-{self.cfg.F_END}Hz")
            
        # 1. 重新生成正交信号 (这是 Loop 中实际使用的)
        self.sig_anchor, self.sig_target = self.processor.generate_orthogonal_signals()
            
        # 2. 重新生成基础 Chirp (兼容旧逻辑，虽然后续可能用不到)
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
            # 简单检查 AudioEngine 状态
            return {
                "audio_ok": self.audio.running,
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
        """Anchor 主循环 (增强 Debug 版)"""
        logger.info("Anchor Loop Started with Diagnostics")
        
        while True:
            if not self.running or not self.is_connected:
                time.sleep(0.1)
                continue
            
            try:
                # === 阶段 1: 粗测距 ===
                if self.state == "INIT_RANGING":
                    # 记录时间戳 T0
                    t0_start = time.monotonic()
                    
                    target_delay = 0.5
                    # [Fix] 在 CONFIG 指令中加入频率参数
                    self.net.send_to_target({
                        "cmd": "CONFIG", 
                        "mode": "CHIRP", 
                        "reply_delay": target_delay,
                        "f_start": self.cfg.F_START, # 新增：同步起始频率
                        "f_end": self.cfg.F_END      # 新增：同步终止频率
                    })
                    self.net.send_to_target({"cmd": "START_RANGING"})
                    
                    # T1: 发送时刻
                    t1_tx = time.monotonic()
                    logger.info(f"[TimeSlot] TX Triggered at {t1_tx:.4f}s")
                    
                    # [Fix] 使用 correct method name: play_pulse
                    self.audio.play_pulse(self.sig_anchor)
                    
                    # 等待
                    wait_time = target_delay + 0.3
                    time.sleep(wait_time)
                    
                    # T2: 录音回溯时刻
                    t2_rx = time.monotonic()
                    # [Fix] 使用 correct method name: get_history, argument: duration
                    recording = self.audio.get_history(duration=wait_time + 0.2)
                    
                    logger.info(f"[TimeSlot] RX Fetch at {t2_rx:.4f}s (Fetched {len(recording)} samples)")

                    # --- 诊断：频谱分析 ---
                    q_report = self.processor.analyze_signal_quality(recording, self.cfg.SAMPLE_RATE)
                    print(self.processor.render_ascii_spectrum(q_report))
                    
                    # 发送频谱数据给前端
                    freqs = q_report['freqs']
                    mags = q_report['spectrum_mag']
                    
                    if len(mags) > 300:
                        viz_mags = mags[:300]
                        viz_freqs = freqs[:300]
                    else:
                        viz_mags = mags
                        viz_freqs = freqs
                        
                    self.emit('spectrum_update', {
                        'freqs': viz_freqs.tolist(),
                        'mags': viz_mags.tolist()
                    })
                    
                    if q_report['max_amp'] < 0.01:
                        logger.warning("[Diag] Signal too weak! Check Mic volume.")
                    elif q_report['is_clipped']:
                        logger.warning("[Diag] Signal clipped! Reduce Mic volume/gain.")
                    
                    # 5. DSP: 正交 + 分段搜索 (Near-Far Fix)
                    # ---------------------------------------------------
                    valid = False
                    delta_time_a = 0
                    
                    # A. 寻找自听峰 (t_A1) - Region A
                    corr_self = self.processor.calculate_correlation(recording, self.sig_anchor)
                    abs_self = np.abs(corr_self)
                    
                    search_len_a = int(self.cfg.SAMPLE_RATE * 0.2)
                    if search_len_a > len(abs_self): search_len_a = len(abs_self)
                    
                    region_a = abs_self[:search_len_a]
                    peaks_a, _ = signal.find_peaks(region_a, height=np.max(region_a)*0.3, distance=1000)
                    
                    # B. 寻找 Target 回声 (t_A3) - Region B
                    corr_remote = self.processor.calculate_correlation(recording, self.sig_target)
                    abs_remote = np.abs(corr_remote)
                    
                    split_idx = int(self.cfg.SAMPLE_RATE * (target_delay * 0.8))
                    
                    peaks_b_global_indices = []
                    if split_idx < len(abs_remote):
                        region_b = abs_remote[split_idx:]
                        # 动态阈值: 确保至少大于 0.5 (底噪)
                        thresh_b = max(0.5, np.max(region_b) * self.peak_threshold)
                        peaks_b_local, _ = signal.find_peaks(region_b, height=thresh_b, distance=1000)
                        peaks_b_global_indices = [p + split_idx for p in peaks_b_local]
                        
                    if len(peaks_a) > 0 and len(peaks_b_global_indices) > 0:
                        idx_a1 = peaks_a[np.argmax(region_a[peaks_a])]
                        best_b_local_idx = np.argmax(abs_remote[peaks_b_global_indices])
                        idx_a3 = peaks_b_global_indices[best_b_local_idx]
                        
                        delta_samples = idx_a3 - idx_a1
                        delta_time_a = self.processor.sample_to_time(delta_samples)
                        valid = True
                        
                        # 估算绝对到达时间 (仅供 Debug)
                        t_rec_end = t2_rx
                        abs_t_a1 = t_rec_end - (len(recording) - idx_a1)/self.cfg.SAMPLE_RATE
                        abs_t_a3 = t_rec_end - (len(recording) - idx_a3)/self.cfg.SAMPLE_RATE
                        
                        logger.info(f"Anchor Locked: tA1={idx_a1} tA3={idx_a3} (Ortho+Window)")
                        logger.info(f"[TimeSlot] Peaks: Self@{abs_t_a1:.4f}s, Remote@{abs_t_a3:.4f}s")

                    # 7. 更新 UI 波形
                    vis_wave = recording[::50].tolist()
                    self.emit('waveform_update', {'data': vis_wave})
                    
                    if not valid:
                         max_self = np.max(abs_self[:search_len_a]) if len(abs_self) > 0 else 0
                         msg = f"Miss. SelfMax={max_self:.1f}"
                         logger.warning(msg)
                         self.emit('result_update', {'valid': False, 'msg': msg})
                         time.sleep(0.1)
                         continue

                    # 8. 等待 Target 数据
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
                        
                        self.last_dist = dist_cm
                    else:
                        logger.warning("Waiting for Target data...")

                elif self.state == "TRACKING":
                    pass

                time.sleep(0.05)

            except Exception as e:
                logger.error(f"Loop Error: {e}")
                import traceback
                traceback.print_exc()
                self.state = "INIT_RANGING"
                time.sleep(1.0)