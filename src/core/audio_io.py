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
        self._warmed = False


    def play_blocking(self, samples: np.ndarray) -> None:
        """
        阻塞播放音频。
        """
        if samples is None or len(samples) == 0:
            return
        if getattr(self, "_sd", None) is None:
            raise RuntimeError("sounddevice not available; cannot play audio")
        peak = float(np.max(np.abs(samples))) if len(samples) else 0.0
        rms = float(np.sqrt(np.mean(np.square(samples)))) if len(samples) else 0.0
        print(
            f"[AudioIO] play_blocking len={len(samples)} sr={self.cfg.sample_rate} "
            f"dev_play={self.cfg.playback_device} peak={peak:.4f} rms={rms:.4f}"
        )
        # Ensure correct channel shape
        if samples.ndim == 1 and self.cfg.channels == 2:
            samples = np.column_stack([samples, samples])
        elif samples.ndim == 1 and self.cfg.channels == 1:
            samples = samples.reshape(-1, 1)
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
        print(
            f"[AudioIO] record_blocking start dur={duration_s:.3f}s frames={frames} "
            f"sr={self.cfg.sample_rate} dev_rec={self.cfg.record_device} ch={self.cfg.channels}"
        )
        # warm-up: discard a short pre-record on first call to avoid device wake-up gap
        if not getattr(self, "_warmed", False):
            warm_frames = min(frames, int(0.1 * self.cfg.sample_rate))
            try:
                _ = self._sd.rec(
                    warm_frames,
                    samplerate=self.cfg.sample_rate,
                    channels=self.cfg.channels,
                    dtype="float32",
                )
                self._sd.wait()
            except Exception:
                pass
            self._warmed = True

        start_ts = time.monotonic()
        recorded = self._sd.rec(
            frames,
            samplerate=self.cfg.sample_rate,
            channels=self.cfg.channels,
            dtype="float32",
        )
        self._sd.wait()
        samples = recorded.flatten().astype(np.float32)
        print(
            f"[AudioIO] record_blocking done len={len(samples)} "
            f"peak={np.max(np.abs(samples)) if len(samples) else 0:.6f}"
        )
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
        
