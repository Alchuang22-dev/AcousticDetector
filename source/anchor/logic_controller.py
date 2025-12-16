# anchor/logic_controller.py
import threading
import time
import numpy as np
import json
from datetime import datetime
from common.config import SystemConfig
from common.acoustic_io import AcousticDevice
from common.dsp_utils import SignalProcessor
from common.net_transport import AnchorServer
from common.logger import setup_logger

logger = setup_logger("AnchorCtrl")

class AnchorLogic:
    def __init__(self, event_emitter):
        """
        event_emitter: 一个函数，用于向 Web 前端推送数据 (socketio.emit)
        """
        self.emit = event_emitter
        self.cfg = SystemConfig
        self.running = False
        self.is_connected = False
        
        # 模块初始化
        self.audio = AcousticDevice()
        self.net = AnchorServer(self.cfg.DEFAULT_PORT)
        self.processor = SignalProcessor()
        
        # 预生成 Chirp 信号
        self.chirp = self.processor.generate_chirp()
        
        # 启动网络服务
        self.net.start(on_client_connected=self._on_target_connect)
        
        # 启动主循环线程
        self.thread = threading.Thread(target=self._loop, daemon=True)
        self.thread.start()

    def _on_target_connect(self, conn, addr):
        self.is_connected = True
        logger.info(f"UI Update: Target Connected {addr}")
        self.emit('status_update', {'connected': True, 'ip': addr[0]})

    def start_ranging(self):
        if not self.is_connected:
            logger.warning("Cannot start: Target not connected")
            return False
        self.running = True
        logger.info("Ranging Started")
        return True

    def stop_ranging(self):
        self.running = False
        logger.info("Ranging Stopped")

    def get_health_status(self):
        """物理设备健康检查"""
        try:
            devs = self.audio.list_devices()
            # 简单检查：是否有输入输出设备
            has_in = any(d['max_input_channels'] > 0 for d in devs)
            has_out = any(d['max_output_channels'] > 0 for d in devs)
            
            return {
                "audio_ok": has_in and has_out,
                "device_count": len(devs),
                "default_sample_rate": self.cfg.SAMPLE_RATE,
                "net_port": self.cfg.DEFAULT_PORT
            }
        except Exception as e:
            return {"audio_ok": False, "error": str(e)}

    def update_config(self, new_cfg):
        """允许前端动态调整采样率等 (需要重启生效的部分暂未实现)"""
        # 示例：更新录音时长
        if 'rec_duration' in new_cfg:
            self.cfg.REC_DURATION = float(new_cfg['rec_duration'])
        logger.info(f"Config updated: {new_cfg}")

    def _loop(self):
        """BeepBeep 主循环 """
        while True:
            if not self.running or not self.is_connected:
                time.sleep(0.1)
                continue
            
            try:
                # 1. 通知 Target 开始 (发送指令)
                self.net.send_to_target({"cmd": "START_RANGING"})
                
                # 2. 本地发声与录音 (阻塞直到完成)
                # Anchor 先发声，或者几乎同时。BeepBeep 允许时序偏差。
                # 关键是记录下 Anchor 听到自己 (t_A1) 和听到 Target (t_A3) 的时刻
                recording = self.audio.play_and_record(self.chirp)
                
                # 3. 信号处理 (计算 Delta_Ta)
                # 计算互相关
                corr = self.processor.calculate_correlation(recording, self.chirp)
                # 寻找双峰
                p1, p2, valid = self.processor.find_beepbeep_peaks(corr)
                
                # 4. 数据推送 (波形图)
                # 降采样 50 倍以节省带宽，仅用于视觉确认 "是不是噪音"
                vis_wave = recording[::50].tolist() 
                self.emit('waveform_update', {'data': vis_wave})

                if not valid:
                    logger.warning("Peaks not found (Signal weak?)")
                    self.emit('result_update', {'valid': False, 'msg': 'Signal weak'})
                    time.sleep(0.1) # 避免死循环跑飞
                    continue

                # Delta Ta = (t_A3 - t_A1)
                delta_samples_a = p2 - p1
                delta_time_a = self.processor.sample_to_time(delta_samples_a)
                
                # 5. 等待 Target 回传它的 Delta_Tb
                # 阻塞接收，带超时
                target_data = self.net.recv_json(self.net.client_conn) # 注意：这里为了简化直接用了socket recv
                
                if target_data and 'delta_t' in target_data:
                    delta_time_b = float(target_data['delta_t'])
                    
                    # 6. 计算最终距离 D [cite: 50]
                    # D = c/2 * (Delta_Ta - Delta_Tb)
                    # 注意：Delta_Tb 是 (t_B3 - t_B1)。由于 Target 后发声，Target 听到自己(t_B3)比听到Anchor(t_B1)晚很多。
                    # 这里的公式假设 Delta 都是正值且代表 (后 - 前)。
                    
                    dist_cm = (self.cfg.SOUND_SPEED / 2.0) * abs(delta_time_a - delta_time_b)
                    
                    # 推送结果
                    res = {
                        'valid': True,
                        'distance': round(dist_cm, 2),
                        'delta_a': round(delta_time_a * 1000, 2), # ms
                        'delta_b': round(delta_time_b * 1000, 2), # ms
                        'timestamp': datetime.now().strftime("%H:%M:%S")
                    }
                    self.emit('result_update', res)
                else:
                    logger.warning("Target data missing")

                # 控制刷新率 (约 10-20Hz)
                time.sleep(0.05) 

            except Exception as e:
                logger.error(f"Loop Error: {e}")
                self.running = False
                self.emit('error', {'msg': str(e)})