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
        """Anchor 主循环 (修复可视化切片 + 优化回溯窗口)"""
        logger.info("Anchor Loop Started with Diagnostics")
        
        while True:
            if not self.running or not self.is_connected:
                time.sleep(0.1)
                continue
            
            try:
                # === 阶段 1: 粗测距 ===
                if self.state == "INIT_RANGING":
                    # T0: 开始
                    
                    target_delay = 0.5
                    # 发送配置
                    self.net.send_to_target({
                        "cmd": "CONFIG", 
                        "mode": "CHIRP", 
                        "reply_delay": target_delay,
                        "f_start": self.cfg.F_START,
                        "f_end": self.cfg.F_END
                    })
                    self.net.send_to_target({"cmd": "START_RANGING"})
                    
                    # T1: 发送时刻
                    t1_tx = time.monotonic()
                    logger.info(f"[TimeSlot] TX Triggered at {t1_tx:.4f}s")
                    
                    # 播放信号 (音量 0.5 防止削波)
                    self.audio.play_pulse(self.sig_anchor * 0.5)
                    
                    # [Fix 1] 增加等待时间，防止 tA1 落在缓冲区边缘
                    # 之前是 +0.3，现在 +0.5，保证录音包含完整的发射过程
                    wait_time = target_delay + 0.5
                    time.sleep(wait_time)
                    
                    # T2: 录音回溯时刻
                    t2_rx = time.monotonic()
                    # 回溯时长也要相应增加
                    recording = self.audio.get_history(duration=wait_time + 0.5)
                    
                    logger.info(f"[TimeSlot] RX Fetch at {t2_rx:.4f}s (Fetched {len(recording)} samples)")

                    # --- DSP 处理 ---
                    # 1. 带通滤波 (滤除 161Hz 削波噪声)
                    clean_recording = self.processor.apply_filter(recording)
                    
                    # 2. 频谱分析 & 可视化修复
                    q_report = self.processor.analyze_signal_quality(clean_recording, self.cfg.SAMPLE_RATE)
                    print(self.processor.render_ascii_spectrum(q_report))
                    
                    freqs = q_report['freqs']
                    mags = q_report['spectrum_mag']
                    
                    # [Fix 2] 可视化降采样：不要只切前300个，而是均匀抽样
                    # 这样前端就能看到完整的 0-24kHz 频谱，而不是只看到低频
                    if len(mags) > 300:
                        step = len(mags) // 300
                        viz_mags = mags[::step]
                        viz_freqs = freqs[::step]
                    else:
                        viz_mags = mags
                        viz_freqs = freqs
                        
                    self.emit('spectrum_update', {
                        'freqs': viz_freqs.tolist(),
                        'mags': viz_mags.tolist()
                    })
                    
                    # --- 互相关计算 ---
                    valid = False
                    delta_time_a = 0
                    
                    # A. 寻找自听峰 (Region A)
                    corr_self = self.processor.calculate_correlation(clean_recording, self.sig_anchor)
                    abs_self = np.abs(corr_self)
                    
                    # 搜索范围扩大到 0.4s，防止漏掉开头
                    search_len_a = int(self.cfg.SAMPLE_RATE * 0.4)
                    if search_len_a > len(abs_self): search_len_a = len(abs_self)
                    
                    region_a = abs_self[:search_len_a]
                    peaks_a, _ = signal.find_peaks(region_a, height=np.max(region_a)*0.3, distance=1000)
                    
                    # B. 寻找 Target 回声 (Region B)
                    corr_remote = self.processor.calculate_correlation(clean_recording, self.sig_target)
                    abs_remote = np.abs(corr_remote)
                    
                    split_idx = int(self.cfg.SAMPLE_RATE * (target_delay * 0.8))
                    
                    peaks_b_global = []
                    if split_idx < len(abs_remote):
                        region_b = abs_remote[split_idx:]
                        # 动态阈值
                        thresh_b = max(0.5, np.max(region_b) * self.peak_threshold)
                        peaks_b_local, _ = signal.find_peaks(region_b, height=thresh_b, distance=1000)
                        peaks_b_global = [p + split_idx for p in peaks_b_local]
                        
                    if len(peaks_a) > 0 and len(peaks_b_global) > 0:
                        idx_a1 = peaks_a[np.argmax(region_a[peaks_a])]
                        idx_a3 = peaks_b_global[np.argmax(abs_remote[peaks_b_global])]
                        
                        delta_samples = idx_a3 - idx_a1
                        delta_time_a = self.processor.sample_to_time(delta_samples)
                        valid = True
                        
                        logger.info(f"Anchor Locked: tA1={idx_a1} tA3={idx_a3} (Ortho+Window)")
                        
                        # 如果 tA1 太小，说明我们切到了信号边缘，需要警告
                        if idx_a1 < 100:
                            logger.warning(f"⚠️ Warning: tA1={idx_a1} is too close to start! Latency measurement may be inaccurate.")

                    # 更新波形 (降采样以提高 UI 性能)
                    vis_wave = clean_recording[::50].tolist()
                    self.emit('waveform_update', {'data': vis_wave})
                    
                    if not valid:
                         msg = "Miss. Waiting for signal..."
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