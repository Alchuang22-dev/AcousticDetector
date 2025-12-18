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
        self.audio = AudioEngine() # 使用新的引擎
        self.audio.start()         # 启动后台音频流 (常开!)
        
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
                    self.net.send_to_target({
                        "cmd": "CONFIG", 
                        "mode": "CHIRP", 
                        "reply_delay": target_delay
                    })
                    self.net.send_to_target({"cmd": "START_RANGING"})
                    
                    # T1: 发送时刻
                    t1_tx = time.monotonic()
                    logger.info(f"[TimeSlot] TX Triggered at {t1_tx:.4f}s")
                    
                    self.audio.play_signal(self.sig_anchor)
                    
                    # 等待
                    wait_time = target_delay + 0.3
                    time.sleep(wait_time)
                    
                    # T2: 录音回溯时刻
                    t2_rx = time.monotonic()
                    recording = self.audio.get_latest_recording(duration_sec=wait_time + 0.2)
                    
                    logger.info(f"[TimeSlot] RX Fetch at {t2_rx:.4f}s (Fetched {len(recording)} samples)")

                    # --- 诊断：频谱分析 ---
                    # 我们只分析最近 0.1s 的数据 (可能是 Target 的回声) 
                    # 或者是整个录音的概况
                    q_report = self.processor.analyze_signal_quality(recording, self.cfg.SAMPLE_RATE)
                    
                    # 打印 ASCII 频谱 (关键调试信息)
                    print(self.processor.render_ascii_spectrum(q_report))
                    
                    # 如果发生削波或音量过小，给出建议
                    if q_report['max_amp'] < 0.01:
                        logger.warning("[Diag] Signal too weak! Check Mic volume.")
                    elif q_report['is_clipped']:
                        logger.warning("[Diag] Signal clipped! Reduce Mic volume/gain.")
                    
                    # 5. DSP: 正交 + 分段搜索 (Near-Far Fix)
                    # ---------------------------------------------------
                    # A. 寻找自听峰 (t_A1)
                    # 使用 sig_anchor (Up-Chirp) 进行相关
                    corr_self = self.processor.calculate_correlation(recording, self.sig_anchor)
                    abs_self = np.abs(corr_self)
                    
                    # 自听限制在 0 ~ 0.2s 内搜索 (Region A)
                    search_len_a = int(self.cfg.SAMPLE_RATE * 0.2)
                    if search_len_a > len(abs_self): search_len_a = len(abs_self)
                    
                    region_a = abs_self[:search_len_a]
                    peaks_a, _ = signal.find_peaks(region_a, height=np.max(region_a)*0.3, distance=1000)
                    
                    # B. 寻找 Target 回声 (t_A3)
                    # 使用 sig_target (Down-Chirp) 进行相关 -> 正交性抑制了自听信号！
                    corr_remote = self.processor.calculate_correlation(recording, self.sig_target)
                    abs_remote = np.abs(corr_remote)
                    
                    # 回声限制在 target_delay*0.8 之后搜索 (Region B)
                    # 结合了正交性和时间窗，双重保险
                    split_idx = int(self.cfg.SAMPLE_RATE * (target_delay * 0.8))
                    
                    peaks_b_global_indices = []
                    if split_idx < len(abs_remote):
                        region_b = abs_remote[split_idx:]
                        # 阈值：低一点，防止信号弱
                        thresh_b = max(0.5, np.max(region_b) * 0.2)
                        peaks_b_local, _ = signal.find_peaks(region_b, height=thresh_b, distance=1000)
                        # 转换回全局索引
                        peaks_b_global_indices = [p + split_idx for p in peaks_b_local]
                        
                    # 假设我们找到了 idx_a1 和 idx_a3
                    # 我们将其转换为绝对时间戳输出，方便对比
                    if valid:
                        # 估算绝对到达时间
                        # recording 的结束时间约为 t2_rx
                        # 采样点 i 的时间 = t2_rx - (len - i)/fs
                        t_rec_end = t2_rx
                        abs_t_a1 = t_rec_end - (len(recording) - idx_a1)/self.cfg.SAMPLE_RATE
                        abs_t_a3 = t_rec_end - (len(recording) - idx_a3)/self.cfg.SAMPLE_RATE
                        
                        logger.info(f"[TimeSlot] Peaks: Self@{abs_t_a1:.4f}s, Remote@{abs_t_a3:.4f}s")
                        logger.info(f"[TimeSlot] Delta Sample: {idx_a3 - idx_a1} ({delta_time_a*1000:.2f}ms)")

                    # ---------------------------------------------------
                    
                    # 6. 计算逻辑
                    delta_time_a = 0
                    valid = False
                    
                    if len(peaks_a) > 0 and len(peaks_b_global_indices) > 0:
                        # 锁定峰值
                        idx_a1 = peaks_a[np.argmax(region_a[peaks_a])] # 最强的自听
                        # 找 Region B 里最强的回声
                        # 注意：要在 region_b 的结果里找最大值对应的索引
                        best_b_local_idx = np.argmax(abs_remote[peaks_b_global_indices])
                        idx_a3 = peaks_b_global_indices[best_b_local_idx]
                        
                        delta_samples = idx_a3 - idx_a1
                        delta_time_a = self.processor.sample_to_time(delta_samples)
                        valid = True
                        
                        logger.info(f"Anchor Locked: tA1={idx_a1} tA3={idx_a3} (Ortho+Window)")

                    # 7. 更新 UI 波形 (显示原始录音)
                    vis_wave = recording[::50].tolist()
                    self.emit('waveform_update', {'data': vis_wave})
                    
                    if not valid:
                         msg = f"Miss. SelfMax={np.max(abs_self[:search_len_a]):.1f}"
                         logger.warning(msg)
                         self.emit('result_update', {'valid': False, 'msg': msg})
                         time.sleep(0.1)
                         continue
                     
                                    # --- 诊断：频谱分析 ---
                    q_report = self.processor.analyze_signal_quality(recording, self.cfg.SAMPLE_RATE)
                    print(self.processor.render_ascii_spectrum(q_report))
                    
                    # [新增] 发送频谱数据给前端
                    # 为了减少带宽，我们只发送部分数据或降采样
                    # 这里简单的将频谱分为 100 个点发送
                    freqs = q_report['freqs']
                    mags = q_report['spectrum_mag']
                    
                    # 简单的降采样策略：取前 N 个点 (覆盖 0 ~ 10kHz 足够了)
                    # 假设采样率 44.1k，N=1024 FFT，分辨率约 43Hz
                    # 发送前 300 个点大约覆盖 0 ~ 12kHz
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

                    # 8. 等待 Target 数据并计算
                    # 这里使用非阻塞尝试，或者带超时的接收
                    # (假设 net_transport 已支持 recv_json 超时)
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
                        
                        # [状态切换] 成功测距后，切换到追踪模式
                        self.last_dist = dist_cm
                        # self.state = "TRACKING" # 暂时注释，先调通 INIT
                    
                    else:
                        logger.warning("Waiting for Target data...")
                    

                # ==========================================================
                # 阶段 2: 追踪模式 (TRACKING) - 留待后续启用
                # ==========================================================
                elif self.state == "TRACKING":
                    # Tone 追踪逻辑占位
                    pass

                time.sleep(0.05) # 循环间隔

            except Exception as e:
                logger.error(f"Loop Error: {e}")
                import traceback
                traceback.print_exc()
                self.state = "INIT_RANGING"
                time.sleep(1.0)
                