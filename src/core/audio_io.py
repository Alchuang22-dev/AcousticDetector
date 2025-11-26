# core/audio_io.py
from __future__ import annotations

from typing import Optional
import numpy as np

from .config import AudioConfig
from .models import RawRecording


class AudioIO:
    """
    Wrapper for audio playback & recording.
    实现上可以用 sounddevice / PyAudio，这里先留接口。
    """

    def __init__(self, cfg: AudioConfig):
        self.cfg = cfg
        self._stream = None  # 实际实现时替换为底层流对象

    def open(self) -> None:
        """
        TODO: 打开底层音频设备（如需要）。
        """
        

    def play_blocking(self, samples: np.ndarray) -> None:
        """
        TODO: 阻塞播放音频。
        """
        

    def record_blocking(self, duration_s: float) -> RawRecording:
        """
        TODO: 阻塞录音，返回 RawRecording。
        """
        

    def close(self) -> None:
        """
        TODO: 关闭底层音频流。
        """
        
