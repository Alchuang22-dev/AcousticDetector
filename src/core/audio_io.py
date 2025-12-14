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
        打开底层音频设备（如需要）。
        """
        try:
            import sounddevice as sd  # type: ignore
            self._sd = sd
        except ImportError:  # pragma: no cover - optional dependency
            self._sd = None


    def play_blocking(self, samples: np.ndarray) -> None:
        """
        阻塞播放音频。
        """
        if samples is None or len(samples) == 0:
            return
        if getattr(self, "_sd", None) is None:
            raise RuntimeError("sounddevice not available; cannot play audio")
        self._sd.play(samples, self.cfg.sample_rate)
        self._sd.wait()


    def record_blocking(self, duration_s: float) -> RawRecording:
        """
        阻塞录音，返回 RawRecording。
        """
        if getattr(self, "_sd", None) is None:
            raise RuntimeError("sounddevice not available; cannot record audio")
        frames = int(duration_s * self.cfg.sample_rate)
        import time
        start_ts = time.monotonic()
        recorded = self._sd.rec(
            frames,
            samplerate=self.cfg.sample_rate,
            channels=self.cfg.channels,
            dtype="float32",
        )
        self._sd.wait()
        samples = recorded.flatten().astype(np.float32)
        return RawRecording(
            samples=samples,
            sample_rate=self.cfg.sample_rate,
            start_time_monotonic=start_ts,
            device_role="unknown",
        )


    def close(self) -> None:
        """
        关闭底层音频流。
        """
        if getattr(self, "_sd", None) is not None:
            try:
                self._sd.stop()
            except Exception:
                pass
        
