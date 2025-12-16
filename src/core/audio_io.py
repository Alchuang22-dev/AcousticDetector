# core/audio_io.py
from __future__ import annotations

from typing import Optional
import numpy as np
import time

# 假设 AudioConfig 和 RawRecording 仍然被导入
from .config import AudioConfig
from .models import RawRecording


class AudioIO:
    """
    Wrapper for audio playback & recording.
    改为使用 sounddevice 的默认设备，与 anchor_example.py 行为一致。
    """

    def __init__(self, cfg: AudioConfig):
        self.cfg = cfg
        self._stream = None  # 实际实现时替换为底层流对象
        self.open()

    def open(self) -> None:
        """
        打开底层音频设备（如需要）。
        """
        try:
            import sounddevice as sd  # type: ignore
            self._sd = sd
            # 注意：如果 cfg 中的设备指定了，sounddevice 会在内部设置默认值，
            # 但在调用 sd.rec/sd.play 时，如果不传 device 参数，就会使用 sounddevice 的全局默认值。
            # 为了和 anchor_example.py 一致，我们不在这里设置 sounddevice 的默认设备。
        except ImportError:  # pragma: no cover - optional dependency
            self._sd = None
        self._warmed = False
        self._play_warmed = False


    def play_blocking(self, samples: np.ndarray) -> None:
        """
        阻塞播放音频。
        """
        if samples is None or len(samples) == 0:
            return
        if getattr(self, "_sd", None) is None:
            raise RuntimeError("sounddevice not available; cannot play audio")
         # Ensure float32 and safe range
        samples = np.asarray(samples, dtype=np.float32)
        if samples.ndim != 1 and samples.ndim != 2:
            raise ValueError(f"Invalid samples ndim={samples.ndim}")

        # Optional: clip to [-1, 1] to avoid driver mute/limiter surprises
        samples = np.clip(samples, -1.0, 1.0)
        peak = float(np.max(np.abs(samples))) if len(samples) else 0.0
        rms = float(np.sqrt(np.mean(np.square(samples)))) if len(samples) else 0.0
        print(
            f"[AudioIO] play_blocking len={len(samples)} sr={self.cfg.sample_rate} "
            # 删除了 dev_play={self.cfg.playback_device}
            f"peak={peak:.4f} rms={rms:.4f}"
        )
        # Ensure correct channel shape
        if samples.ndim == 1 and self.cfg.channels == 2:
            samples = np.column_stack([samples, samples])

        # # Warm-up similar to anchor_example: start a tiny record + sleep before first play
        # if not getattr(self, "_play_warmed", False):
        #     try:
        #         frames_warm = int(0.05 * self.cfg.sample_rate)
        #         _ = self._sd.rec(
        #             frames_warm,
        #             samplerate=self.cfg.sample_rate,
        #             channels=self.cfg.channels,
        #             dtype="float32",
        #             # !! 不再指定 device，使用默认录音设备 !!
        #         )
        #         self._sd.sleep(50)
        #         self._sd.stop()
        #     except Exception:
        #         pass
        #     self._play_warmed = True

        try:
            # !! 不再指定 device，使用默认播放设备 !!
            self._sd.play(samples, samplerate=self.cfg.sample_rate)
            self._sd.wait()
        except Exception as exc:
            print(f"[AudioIO] play_blocking failed: {exc}")
            raise


    def record_blocking(self, duration_s: float) -> RawRecording:
        """
        阻塞录音，返回 RawRecording。
        """
        if getattr(self, "_sd", None) is None:
            raise RuntimeError("sounddevice not available; cannot record audio")
        frames = int(duration_s * self.cfg.sample_rate)
        print(
            f"[AudioIO] record_blocking start dur={duration_s:.3f}s frames={frames} "
            f"sr={self.cfg.sample_rate} ch={self.cfg.channels}"
            # 删除了 dev_rec={self.cfg.record_device}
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
                    # !! 不再指定 device，使用默认录音设备 !!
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
            # !! 不再指定 device，使用默认录音设备 !!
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
            # meta 中不再包含 record_device
            meta={},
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