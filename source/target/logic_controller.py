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
        self.processor = SignalProcessor() # 这里会初始化滤波器
        
        self.audio = AudioEngine()
        self.audio.start()
        
        self.sig_anchor, self.sig_target = self.processor.generate_orthogonal_signals()
        self.reply_delay = 0.5
        self.peak_threshold = 0.2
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
        self.audio.stop()
        logger.info("Disconnected")

    def get_health_status(self): return {"audio_ok": self.audio.running}
    
    def update_config(self, new_cfg):
        if 'target_delay' in new_cfg: self.reply_delay = float(new_cfg['target_delay'])
        if 'peak_threshold' in new_cfg: self.peak_threshold = float(new_cfg['peak_threshold'])

    def _regenerate_signal(self):
        logger.info(f"Regen Signals: {self.cfg.F_START}-{self.cfg.F_END}Hz")
        self.processor = SignalProcessor() # 重置滤波器范围
        self.sig_anchor, self.sig_target = self.processor.generate_orthogonal_signals()

    def _loop(self):
        logger.info("Target Loop Started")
        
        while self.running and self.is_connected:
            try:
                msg = self.net.recv_from_anchor()
                if not msg: 
                    self.is_connected = False
                    break

                if msg.get('cmd') == 'CONFIG':
                    # ... (配置代码不变，此处省略以节省篇幅，请保留原有的配置处理逻辑) ...
                    # 简写：处理 f_start, f_end, delay
                    if 'reply_delay' in msg: self.reply_delay = float(msg['reply_delay'])
                    if 'f_start' in msg: 
                        self.cfg.F_START = float(msg['f_start'])
                        self._regenerate_signal()
                    logger.info(f"Config Synced: Delay={self.reply_delay}")
                    continue

                if msg.get('cmd') == 'START_RANGING':
                    # 1. Wait Delay
                    time.sleep(self.reply_delay)
                    
                    # 2. Play Reply (音量 0.5)
                    self.audio.play_pulse(self.sig_target * 0.5)
                    
                    # 3. Buffer Wait (关键!)
                    time.sleep(0.3) # 稍微加大一点 buffer 确保录完整
                    
                    # 4. Fetch
                    # 此时 Buffer 里应该包含：[Anchor信号] ... [静音] ... [Self信号]
                    duration_fetch = self.reply_delay + 0.6
                    raw_recording = self.audio.get_history(duration_fetch)
                    
                    # 5. Filter (关键!)
                    clean_recording = self.processor.apply_filter(raw_recording)
                    
                    # === [新增] 诊断数据推送到前端 ===
                    
                    # A. 计算并推送频谱 (检查是否收到 Anchor)
                    q_report = self.processor.analyze_signal_quality(clean_recording, self.cfg.SAMPLE_RATE)
                    mags = q_report['spectrum_mag']
                    freqs = q_report['freqs']
                    
                    # 降采样发送 (防止卡顿)
                    step = max(1, len(mags) // 200)
                    self.emit('spectrum_update', {
                        'freqs': freqs[::step].tolist(),
                        'mags': mags[::step].tolist()
                    })

                    # B. 计算互相关
                    corr_anchor = self.processor.calculate_correlation(clean_recording, self.sig_anchor)
                    corr_self = self.processor.calculate_correlation(clean_recording, self.sig_target)
                    
                    # 推送互相关波形 (归一化以便同屏显示)
                    # 我们只发 abs 值
                    abs_anch = np.abs(corr_anchor)
                    abs_self = np.abs(corr_self)
                    
                    # 简单归一化
                    if np.max(abs_anch) > 0: abs_anch /= np.max(abs_anch)
                    if np.max(abs_self) > 0: abs_self /= np.max(abs_self)
                    
                    # 降采样
                    c_step = max(1, len(abs_anch) // 300)
                    self.emit('correlation_update', {
                        'anchor': abs_anch[::c_step].tolist(),
                        'self': abs_self[::c_step].tolist()
                    })

                    # === DSP 寻峰逻辑 (Fix Split Index) ===
                    # Anchor 信号理论上出现在: duration - (0.3 + 0.5) = 0.3s 处
                    # Self 信号理论上出现在:   duration - 0.3 = 0.8s 处
                    # 原来的 split (0.4s) 太紧了，容易切掉 Anchor
                    # 我们将分界线移动到两者中间: delay + 0.05 = 0.55s
                    split_idx = int(self.cfg.SAMPLE_RATE * (self.reply_delay + 0.05))
                    
                    # 边界检查
                    if split_idx >= len(abs_anch): split_idx = len(abs_anch) - 1
                    
                    # Region A (Anchor)
                    region_a = abs_anch[:split_idx]
                    # 降低一点阈值 height=0.2 -> 0.15，提高鲁棒性
                    peaks_a, _ = signal.find_peaks(region_a, height=0.15, distance=1000) 
                    
                    # Region B (Self)
                    region_b = abs_self[split_idx:]
                    peaks_b_global = []
                    if len(region_b) > 0:
                        peaks_b_local, _ = signal.find_peaks(region_b, height=0.3, distance=1000)
                        peaks_b_global = [p + split_idx for p in peaks_b_local]
                    
                    if len(peaks_a) > 0 and len(peaks_b_global) > 0:
                        # 取最大峰
                        idx_a = peaks_a[np.argmax(region_a[peaks_a])]
                        idx_b = peaks_b_global[np.argmax(region_b[peaks_b_local])] # 注意索引修正
                        
                        delta_samples = idx_b - idx_a
                        delta_time = self.processor.sample_to_time(delta_samples)
                        
                        logger.info(f"Lock: Anc@{idx_a} Slf@{idx_b} ΔT={delta_time*1000:.1f}ms")
                        self.net.send_to_anchor({'delta_t': delta_time})
                    else:
                        # 详细的失败日志
                        msg = f"Miss. PeakA={len(peaks_a)} PeakB={len(peaks_b_global)}"
                        logger.warning(msg)
                        self.emit('debug_log', {'msg': msg})
                        self.net.send_to_anchor({'error': 'peaks_missing'})

                elif 'distance' in msg:
                    # 转发结果给前端
                    self.emit('result_update', msg)

            except Exception as e:
                logger.error(f"Error: {e}")
                import traceback
                traceback.print_exc()
                self.is_connected = False
                break