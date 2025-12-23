# target/logic_controller.py
import threading
import time
import numpy as np
import scipy.signal as signal
from datetime import datetime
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
        
        # 启动音频引擎
        self.audio = AudioEngine()
        self.audio.start()
        
        self._regenerate_signal()
        self.reply_delay = 0.5
        self.peak_threshold = 0.1 # 默认阈值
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
        # audio.stop() # 可选：Target一般保持音频引擎开启
        logger.info("Disconnected")

    def get_health_status(self): return {"audio_ok": self.audio.running}
    
    def update_config(self, new_cfg):
        if 'target_delay' in new_cfg: self.reply_delay = float(new_cfg['target_delay'])
        if 'peak_threshold' in new_cfg: 
            self.peak_threshold = float(new_cfg['peak_threshold'])
            logger.info(f"Threshold set to {self.peak_threshold}")

    def _regenerate_signal(self):
        logger.info(f"Regen Signals: {self.cfg.F_START}-{self.cfg.F_END}Hz")
        self.processor = SignalProcessor() # 重置滤波器范围
        self.sig_anchor, self.sig_target = self.processor.generate_orthogonal_signals()

    def _loop(self):
        logger.info("Target Loop Started (TWR Mode)")
        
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
                    # === 1. TWR 动作序列 ===
                    # 先等待，再发声 (Target处理延迟)
                    time.sleep(self.reply_delay)
                    
                    # 播放自己的信号 (Target频段)
                    self.audio.play_pulse(self.sig_target * 0.8) # 提高音量
                    
                    # 等待录音完成
                    # 录音时长 = reply_delay + 保护时间
                    rec_duration = self.reply_delay + 0.3
                    time.sleep(0.3) 
                    
                    # 获取录音
                    raw_recording = self.audio.get_history(rec_duration)
                    
                    # === 2. DSP: 提取 2个时间戳 ===
                    
                    # --- A. 寻找 Anchor (T_Rx) ---
                    # [Fix] 使用 apply_filter 提取 Anchor 频段
                    rec_anchor_band = self.processor.apply_filter(raw_recording, mode='anchor')
                    # Anchor 应该在录音前段出现
                    idx_rx, amp_rx = self.processor.find_peak(rec_anchor_band, self.sig_anchor, min_delay_sec=0)

                    # --- B. 寻找 Self (T_Tx) ---
                    # [Fix] 使用 apply_filter 提取 Target 频段
                    rec_self_band = self.processor.apply_filter(raw_recording, mode='target')
                    # Self 应该在 reply_delay 附近出现
                    # 设置盲区为 reply_delay - 0.1s，避免误判
                    idx_tx, amp_tx = self.processor.find_peak(rec_self_band, self.sig_target, min_delay_sec=self.reply_delay - 0.1)

                    # [Debug Log] 关键调试信息
                    logger.info(f"[DSP Debug] AncAmp={amp_rx:.3f} SelfAmp={amp_tx:.3f} (Thresh={self.peak_threshold})")
                    
                    # 阈值检查
                    if amp_rx < self.peak_threshold or amp_tx < self.peak_threshold:
                        logger.warning(f"Weak Signal. AncAmp={amp_rx:.3f} SelfAmp={amp_tx:.3f}")
                        # 发送错误给 Anchor，或者只置空让 Anchor 处理
                        if amp_rx < self.peak_threshold: idx_rx = None
                        if amp_tx < self.peak_threshold: idx_tx = None
                    
                    # === 3. 发送数据 ===
                    if idx_rx is not None and idx_tx is not None:
                        delta_samples = idx_tx - idx_rx
                        delta_time_b = self.processor.sample_to_time(delta_samples)
                        
                        logger.info(f"TWR Target: Rx@{idx_rx} Tx@{idx_tx} | ΔTb={delta_time_b*1000:.1f}ms")
                        self.net.send_to_anchor({'delta_t': delta_time_b})
                    else:
                        self.net.send_to_anchor({'error': 'signal_loss'})

                    # === 4. 可视化推送 ===
                    # 频谱图
                    q_report = self.processor.analyze_signal_quality(raw_recording, self.cfg.SAMPLE_RATE)
                    s_step = max(1, len(q_report['spectrum_mag']) // 200)
                    self.emit('spectrum_update', {
                        'freqs': q_report['freqs'][::s_step].tolist(),
                        'mags': q_report['spectrum_mag'][::s_step].tolist()
                    })

                    # 互相关图 (使用滤波后的数据计算，反映真实 DSP 视角)
                    corr_anc_vis = self.processor.calculate_correlation(rec_anchor_band, self.sig_anchor)
                    corr_self_vis = self.processor.calculate_correlation(rec_self_band, self.sig_target)
                    
                    c_step = max(1, len(corr_anc_vis)//300)
                    self.emit('correlation_update', {
                        'anchor': corr_anc_vis[::c_step].tolist(),
                        'self': corr_self_vis[::c_step].tolist()
                    })

                elif 'distance' in msg:
                    # 转发结果给前端
                    self.emit('result_update', msg)

            except Exception as e:
                logger.error(f"Error: {e}")
                self.is_connected = False
                break