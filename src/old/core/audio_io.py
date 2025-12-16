# core/audio_io.py
from __future__ import annotations

import time
import numpy as np

from .config import AudioConfig
from .models import RawRecording


class AudioIO:
    """
    Wrapper for audio playback & recording.
    Keep behavior aligned with anchor_example: use sounddevice defaults, warm-up before first play.
    """

    def __init__(self, cfg: AudioConfig):
        self.cfg = cfg
        self._stream = None
        self.open()

    def open(self) -> None:
        try:
            import sounddevice as sd  # type: ignore
            self._sd = sd
        except ImportError:  # pragma: no cover - optional dependency
            self._sd = None
        self._warmed = False
        self._play_warmed = False

    def play_blocking(self, samples: np.ndarray) -> None:
        """
        Blocking playback using sounddevice defaults; includes warm-up and FALLBACK logic.
        """
        if samples is None or len(samples) == 0:
            return
        if getattr(self, "_sd", None) is None:
            raise RuntimeError("sounddevice not available; cannot play audio")

        samples = np.asarray(samples, dtype=np.float32)
        if samples.ndim not in (1, 2):
            raise ValueError(f"Invalid samples ndim={samples.ndim}")

        samples = np.clip(samples, -1.0, 1.0)
        peak = float(np.max(np.abs(samples))) if len(samples) else 0.0
        rms = float(np.sqrt(np.mean(np.square(samples)))) if len(samples) else 0.0
        print(
            f"[AudioIO] play_blocking len={len(samples)} sr={self.cfg.sample_rate} "
            f"peak={peak:.4f} rms={rms:.4f}"
        )

        if samples.ndim == 1 and self.cfg.channels == 2:
            samples = np.column_stack([samples, samples])

        # Warm-up similar to anchor_example: start a tiny record + sleep before first play
        if not getattr(self, "_play_warmed", False):
            try:
                frames_warm = int(0.05 * self.cfg.sample_rate)
                # 使用默认录音设备进行 Warm-up
                _ = self._sd.rec(
                    frames_warm,
                    samplerate=self.cfg.sample_rate,
                    channels=self.cfg.channels,
                    dtype="float32",
                )
                self._sd.sleep(50)
                self._sd.stop()
            except Exception:
                pass
            self._play_warmed = True

        try:
            # 1. 尝试使用默认播放设备 (即 self.cfg.playback_device，如果为 None 则使用全局默认)
            self._sd.play(samples, samplerate=self.cfg.sample_rate, device=self.cfg.playback_device)
            self._sd.wait()
        except Exception as exc:
            # 2. 如果失败，执行回退逻辑：尝试重置默认设备并重试
            print(f"[AudioIO] play_blocking failed: {exc}. Trying fallback by resetting default device.")
            try:
                # 尝试将 PortAudio 的默认设备重置为 None，触发底层库的自动查找逻辑
                self._sd.default.device = None
                # 重试播放 (不指定 device 参数，依赖新的 PortAudio 默认/自动选择)
                self._sd.play(samples, samplerate=self.cfg.sample_rate) 
                self._sd.wait()
                print("[AudioIO] play_blocking fallback succeeded")
            except Exception as exc2:
                # 3. 如果回退失败，抛出原始异常或回退异常
                print(f"[AudioIO] play_blocking fallback failed: {exc2}")
                # 重新抛出 original exception, 因为它是第一次失败的原因
                # raise exc  # Alternatively, raise exc2 if the fallback failure is more informative
                raise exc2

    def record_blocking(self, duration_s: float) -> RawRecording:
        """
        Blocking record; uses default recording device.
        """
        if getattr(self, "_sd", None) is None:
            raise RuntimeError("sounddevice not available; cannot record audio")
        frames = int(duration_s * self.cfg.sample_rate)
        print(
            f"[AudioIO] record_blocking start dur={duration_s:.3f}s frames={frames} "
            f"sr={self.cfg.sample_rate} ch={self.cfg.channels}"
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
            meta={},
        )

    def close(self) -> None:
        """
        Close underlying audio stream.
        """
        if getattr(self, "_sd", None) is not None:
            try:
                self._sd.stop()
            except Exception:
                pass