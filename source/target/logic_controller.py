# target/logic_controller.py
import threading
import time
import numpy as np
import scipy.signal as signal
from datetime import datetime
from common.config import SystemConfig
from common.acoustic_io import AudioEngine # 使用新的 AudioEngine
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
        
        # 1. 启动全双工音频引擎 (常开)
        self.audio = AudioEngine()
        self.audio.start()
        
        # 2. 生成正交信号
        # Anchor用 sig_anchor (Up-Chirp), Target用 sig_target (Down-Chirp)
        self.sig_anchor, self.sig_target = self.processor.generate_orthogonal_signals()
        
        # 默认参数
        self.reply_delay = 0.5 # 默认延迟加大，适应异步 Buffer
        
        # 动态参数
        self.peak_threshold = 0.2
        
        self.thread = None

    def connect_to_anchor(self, ip):
        ip = ip.strip()
        if ip.startswith("http://"): ip = ip.replace("http://", "")
            
        if self.net.connect(ip, self.cfg.DEFAULT_PORT):
            self.is_connected = True
            self.running = True
            if self.thread is None or not self.thread.is_alive():
                self.thread = threading.Thread(target=self._loop, daemon=True)
                self.thread.start()
            logger.info(f"Connected to Anchor at {ip}")
            return True
        return False
    
    def _regenerate_signal(self):
        """重新生成所有信号 (Chirp + Orthogonal)"""
        logger.info(f"Regenerating Signals: {self.cfg.F_START}-{self.cfg.F_END}Hz")
        # [Fix] 关键！重新生成正交信号，否则 Target 还是发旧频率
        self.sig_anchor, self.sig_target = self.processor.generate_orthogonal_signals()
        self.chirp = self.processor.generate_chirp()

    def disconnect(self):
        self.running = False
        self.is_connected = False
        if self.net.sock:
            self.net.sock.close()
        self.audio.stop() # 记得关闭音频
        logger.info("Disconnected from Anchor")

    def get_health_status(self):
        # 简单检查 AudioEngine 状态
        return {
            "audio_ok": self.audio.running,
            "delay_setting": self.reply_delay
        }

    def update_config(self, new_cfg):
        # Target 主要被动接收 Anchor 的 CONFIG 指令，
        # 但保留这个接口以支持手动微调
        if 'target_delay' in new_cfg:
            self.reply_delay = float(new_cfg['target_delay'])
        if 'peak_threshold' in new_cfg:
            self.peak_threshold = float(new_cfg['peak_threshold'])
        logger.info(f"Config updated locally: {new_cfg}")

    def _loop(self):
        """Target 主循环: 监听 -> 延时 -> 发送 -> 回溯录音 -> 正交分析"""
        logger.info("Target Loop Started (Hot Engine)")
        
        while self.running and self.is_connected:
            try:
                # 1. 接收指令
                msg = self.net.recv_from_anchor()
                if not msg: 
                    logger.warning("Connection lost")
                    self.is_connected = False
                    self.emit('status_update', {'connected': False})
                    break

                # === 处理配置指令 ===
                if msg.get('cmd') == 'CONFIG':
                    regen = False
                    if 'reply_delay' in msg:
                        self.reply_delay = float(msg['reply_delay'])
                    
                    # [Fix] 解析频率参数
                    if 'f_start' in msg:
                        self.cfg.F_START = float(msg['f_start'])
                        regen = True
                    if 'f_end' in msg:
                        self.cfg.F_END = float(msg['f_end'])
                        regen = True
                        
                    if regen:
                        self._regenerate_signal()
                        
                    logger.info(f"Synced Config: Delay={self.reply_delay}s Freq={self.cfg.F_START}-{self.cfg.F_END}")
                    continue

                # === 处理测距指令 ===
                if msg.get('cmd') == 'START_RANGING':
                    
                    # T0: 收到指令
                    t_cmd_recv = time.monotonic()
                    logger.info(f"[TimeSlot] CMD Recv at {t_cmd_recv:.4f}s")
                    # 2. 执行延时 (模拟处理时间)
                    # 因为 AudioEngine 是热的，这里 sleep 就是真实的物理延时
                    
                    time.sleep(self.reply_delay)
                    
                    # T1: 发送回应
                    t_tx = time.monotonic()
                    logger.info(f"[TimeSlot] TX Reply at {t_tx:.4f}s (Delay={self.reply_delay}s)")
                    # 3. 播放 Target 信号 (Down-Chirp)
                    self.audio.play_pulse(self.sig_target)
                    
                    # 4. 回溯录音
                    # 我们需要捞取过去的数据，包含:
                    # [Anchor到达] ... [ReplyDelay] ... [Self发送]
                    # 录音长度 = Delay + 0.2s(Anchor提前量) + 0.1s(Self余量)
                    duration_to_fetch = self.reply_delay + 0.3
                    recording = self.audio.get_history(duration_to_fetch)
                    
                    # --- 诊断 ---
                    q_report = self.processor.analyze_signal_quality(recording, self.cfg.SAMPLE_RATE)
                    print(self.processor.render_ascii_spectrum(q_report))
                    
                    # 5. DSP: 正交 + 分段搜索
                    # ---------------------------------------------------
                    
                    # A. 寻找 Anchor 信号 (t_B1) - 在前半段
                    # 使用 sig_anchor (Up-Chirp) 相关
                    corr_anchor = self.processor.calculate_correlation(recording, self.sig_anchor)
                    abs_anchor = np.abs(corr_anchor)
                    
                    # 切分点: 在 Reply Delay 之前
                    split_idx = int(self.cfg.SAMPLE_RATE * (self.reply_delay * 0.9))
                    if split_idx > len(abs_anchor): split_idx = len(abs_anchor)
                    
                    region_a = abs_anchor[:split_idx]
                    peaks_a = []
                    if len(region_a) > 0:
                        # Anchor 信号较弱，使用低阈值
                        thresh_a = max(0.5, np.max(region_a) * 0.25)
                        peaks_a, _ = signal.find_peaks(region_a, height=thresh_a, distance=1000)

                    # B. 寻找 Self 信号 (t_B3) - 在后半段
                    # 使用 sig_target (Down-Chirp) 相关
                    corr_self = self.processor.calculate_correlation(recording, self.sig_target)
                    abs_self = np.abs(corr_self)
                    
                    region_b = abs_self[split_idx:]
                    peaks_b_global = []
                    if len(region_b) > 0:
                        # Self 信号极强，阈值高
                        thresh_b = max(1.0, np.max(region_b) * 0.3)
                        peaks_b_local, _ = signal.find_peaks(region_b, height=thresh_b, distance=1000)
                        peaks_b_global = [p + split_idx for p in peaks_b_local]

                    # ---------------------------------------------------

                    valid = False
                    delta_time = 0
                    
                    # 更新波形图
                    vis_wave = recording[::50].tolist()
                    self.emit('waveform_update', {'data': vis_wave})

                    if len(peaks_a) > 0 and len(peaks_b_global) > 0:
                        # 锁定峰值
                        idx_b1 = peaks_a[np.argmax(region_a[peaks_a])] # Anchor
                        
                        # 在 Region B 找最强的 Self
                        # 注意: 要用 abs_self[peaks_b_global] 来找最大值
                        best_b_idx = np.argmax(abs_self[peaks_b_global])
                        idx_b3 = peaks_b_global[best_b_idx]
                        
                        delta_samples = idx_b3 - idx_b1
                        delta_time = self.processor.sample_to_time(delta_samples)
                        valid = True
                        
                        logger.info(f"Target Locked: Anchor={np.max(region_a):.1f} Self={np.max(region_b):.1f}")
                        
                        # 发送结果
                        self.net.send_to_anchor({'delta_t': delta_time})
                        self.emit('debug_log', {'msg': f'Processed: ΔTb={delta_time*1000:.2f}ms'})
                    else:
                        m1 = np.max(region_a) if len(region_a) > 0 else 0
                        m2 = np.max(region_b) if len(region_b) > 0 else 0
                        msg = f"Miss. AnchorMax={m1:.1f} SelfMax={m2:.1f}"
                        logger.warning(msg)
                        self.net.send_to_anchor({'error': 'peaks_missing'})
                        self.emit('debug_log', {'msg': msg})

                elif 'distance' in msg:
                    res = msg
                    res['timestamp'] = datetime.now().strftime("%H:%M:%S")
                    self.emit('result_update', res)

            except Exception as e:
                logger.error(f"Target Loop Error: {e}")
                import traceback
                traceback.print_exc()
                self.is_connected = False
                self.emit('status_update', {'connected': False})
                break