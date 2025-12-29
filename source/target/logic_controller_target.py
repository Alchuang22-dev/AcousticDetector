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
        
        self.audio = AudioEngine()
        self.audio.start()
        
        self._regenerate_signal()
        self.reply_delay = 0.5 # 默认延迟
        self.peak_threshold = 0.15 # NCC 阈值通常设为 0.3 - 0.5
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
        logger.info("Disconnected")

    def get_health_status(self): return {"audio_ok": True} # 简化
    
    def update_config(self, new_cfg):
        if 'target_delay' in new_cfg: self.reply_delay = float(new_cfg['target_delay'])
        if 'peak_threshold' in new_cfg: 
            self.peak_threshold = float(new_cfg['peak_threshold'])

    def _regenerate_signal(self):
        logger.info(f"Regen Signals: {self.cfg.F_START}-{self.cfg.F_END}Hz")
        self.processor = SignalProcessor()
        self.sig_anchor, self.sig_target = self.processor.generate_orthogonal_signals()

    def _loop(self):
        logger.info("Target Loop Started (Precision Stream Mode)")
        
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
                    # === 1. TWR 动作序列 (流式样本计数) ===
                    
                    # 设定参数
                    # 录音时长 = 延迟 + 信号长 + 冗余
                    rec_duration = self.reply_delay + 1.2 
                    
                    logger.info(f"Exec Precision Seq. Delay={self.reply_delay}s")
                    
                    # [关键] 执行原子化测距
                    # 这行代码保证了：Target 信号是在准确的 delay 样本数之后发出的
                    raw_recording = self.audio.measure_precision_sequence(
                        signal_to_play=self.sig_target * 0.8, # 低音量
                        delay_seconds=self.reply_delay,
                        rec_duration_seconds=rec_duration
                    )
                    
                    if len(raw_recording) == 0:
                        logger.error("Audio IO failed")
                        continue
                    
                    # === 2. DSP: 提取 2个时间戳 ===
                    
                    # A. 寻找 Anchor (T_Rx)
                    # 理论上 Anchor 信号在开头出现 (0.0s + 飞行时间)
                    idx_rx, val_rx = self.processor.find_peak(
                        raw_recording, 
                        self.sig_anchor, 
                        min_delay_sec=0.005
                    )

                    # B. 寻找 Self (T_Tx)
                    # 理论上 Self 信号在 reply_delay 时刻出现 (因为是我们自己播的)
                    # 加上声卡回路延迟，会稍晚于 reply_delay
                    idx_tx, val_tx = self.processor.find_peak(
                        raw_recording, 
                        self.sig_target, 
                        min_delay_sec=self.reply_delay - 0.05
                    )

                    logger.info(f"[DSP] RxVal={val_rx:.2f} TxVal={val_tx:.2f}")
                    
                    # 阈值检查 (基于 NCC 相似度)
                    if val_rx < self.peak_threshold: idx_rx = None
                    if val_tx < self.peak_threshold: idx_tx = None
                    
                    # === 3. 发送数据 ===
                    if idx_rx is not None and idx_tx is not None:
                        # 计算样本差
                        delta_samples = idx_tx - idx_rx
                        # 转为时间
                        delta_time_b = self.processor.sample_to_time(delta_samples)
                        
                        logger.info(f"Target: Δsamples={delta_samples} -> ΔTb={delta_time_b*1000:.1f}ms")
                        self.net.send_to_anchor({'delta_t': delta_time_b})
                    else:
                        self.net.send_to_anchor({'error': 'signal_loss'})

                    # === 4. 可视化推送 ===
                    # 频谱图 (降低发送频率以节省带宽)
                    if np.random.rand() < 0.3: 
                        q_report = self.processor.analyze_signal_quality(raw_recording, self.cfg.SAMPLE_RATE)
                        s_step = max(1, len(q_report['spectrum_mag']) // 100)
                        self.emit('spectrum_update', {
                            'freqs': q_report['freqs'][::s_step].tolist(),
                            'mags': q_report['spectrum_mag'][::s_step].tolist()
                        })

                        # 互相关图
                        # 仅用于调试，计算量大，可按需开启
                        # corr_anc = self.processor.calculate_correlation(raw_recording, self.sig_anchor)
                        # self.emit('correlation_update', {'anchor': corr_anc[::100].tolist(), 'self': []})

                elif 'distance' in msg:
                    self.emit('result_update', msg)

            except Exception as e:
                logger.error(f"Error: {e}")
                self.is_connected = False
                break