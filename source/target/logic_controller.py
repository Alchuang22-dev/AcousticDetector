# target/logic_controller.py
import threading
import time
import numpy as np
from datetime import datetime
from common.config import SystemConfig
from common.acoustic_io import AcousticDevice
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
        
        # 模块初始化
        self.audio = AcousticDevice()
        self.net = TargetClient()
        self.processor = SignalProcessor()
        
        # 预生成 Chirp 信号
        self.chirp = self.processor.generate_chirp()
        
        # 接收线程
        self.thread = None

    def connect_to_anchor(self, ip):
        """连接到 Anchor"""
        if self.net.connect(ip, self.cfg.DEFAULT_PORT):
            self.is_connected = True
            self.running = True
            
            # 启动监听循环
            if self.thread is None or not self.thread.is_alive():
                self.thread = threading.Thread(target=self._loop, daemon=True)
                self.thread.start()
            
            logger.info(f"Connected to Anchor at {ip}")
            return True
        return False

    def disconnect(self):
        self.running = False
        self.is_connected = False
        if self.net.sock:
            self.net.sock.close()
        logger.info("Disconnected from Anchor")

    def get_health_status(self):
        """复用 Anchor 的健康检查逻辑"""
        try:
            devs = self.audio.list_devices()
            has_in = any(d['max_input_channels'] > 0 for d in devs)
            has_out = any(d['max_output_channels'] > 0 for d in devs)
            return {
                "audio_ok": has_in and has_out,
                "device_count": len(devs),
                "delay_setting": self.cfg.TARGET_DELAY
            }
        except Exception as e:
            return {"audio_ok": False, "error": str(e)}

    def update_config(self, new_cfg):
        if 'target_delay' in new_cfg:
            self.cfg.TARGET_DELAY = float(new_cfg['target_delay'])
        logger.info(f"Config updated: {new_cfg}")

    def _loop(self):
        """Target 主循环：监听 -> 响应"""
        logger.info("Target Loop Started")
        
        while self.running and self.is_connected:
            try:
                # 1. 阻塞等待 Anchor 的指令
                msg = self.net.recv_from_anchor()
                if not msg: break 

                if msg.get('cmd') == 'START_RANGING':
                    # [修复] 移除 time.sleep，改为在信号前填充静音
                    # 这样 Target 可以立即开始录音，不错过 Anchor 的信号
                    
                    # time.sleep(self.cfg.TARGET_DELAY)  <-- 删除这行
                    
                    # 1. 构造含静音的发射信号
                    delay_samples = int(self.cfg.SAMPLE_RATE * self.cfg.TARGET_DELAY)
                    silence = np.zeros(delay_samples)
                    # 发射信号 = [静音 + Chirp]
                    emission_signal = np.concatenate([silence, self.chirp])
                    
                    # 2. 立即播放并录音 (录音长度需要相应增加以容纳延迟)
                    # 确保录音时长足够覆盖：延迟 + Chirp + 额外冗余
                    rec_len = self.cfg.TARGET_DELAY + self.cfg.REC_DURATION
                    recording = self.audio.play_and_record(emission_signal, rec_duration=rec_len)
                    
                    # 3. 信号处理
                    corr = self.processor.calculate_correlation(recording, self.chirp)
                    p1, p2, valid = self.processor.find_beepbeep_peaks(corr)
                    
                    # 推送波形 (降采样)
                    vis_wave = recording[::50].tolist()
                    self.emit('waveform_update', {'data': vis_wave})
                    
                    if valid:
                        # [cite_start]计算 Delta Tb = (t_B3 - t_B1) [cite: 49]
                        # t_B1: 收到 Anchor (先)
                        # t_B3: 收到 自己 (后，因为有 TARGET_DELAY)
                        delta_samples = p2 - p1
                        delta_time = self.processor.sample_to_time(delta_samples)
                        
                        # 5. 发送结果回 Anchor
                        self.net.send_to_anchor({'delta_t': delta_time})
                        
                        # 仅供本地显示的中间结果
                        self.emit('debug_log', {'msg': f'Processed: ΔTb={delta_time*1000:.2f}ms'})
                    else:
                        logger.warning("Peaks not found on Target")
                        # 发送空包或错误标识，防止 Anchor 死等
                        self.net.send_to_anchor({'error': 'peaks_missing'})

                # --- 收到最终结果 (可选，Anchor 算完发回来用于展示) ---
                elif 'distance' in msg:
                    # 这里假设 Anchor 算完后会广播结果给 Target 显示
                    res = msg
                    res['timestamp'] = datetime.now().strftime("%H:%M:%S")
                    self.emit('result_update', res)

            except Exception as e:
                logger.error(f"Target Loop Error: {e}")
                self.is_connected = False
                self.emit('status_update', {'connected': False})
                break