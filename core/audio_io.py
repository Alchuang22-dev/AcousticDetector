# core/audio_io.py
from __future__ import annotations
import threading
import numpy as np
import sounddevice as sd

from .config import AudioConfig


class AudioFrontEnd:
    def __init__(self, cfg: AudioConfig) -> None:
        self.cfg = cfg
        self._lock = threading.Lock()

    def play_and_record(self, playback: np.ndarray) -> np.ndarray:
        with self._lock:
            samples = playback.astype(np.float32).reshape(-1, 1)
            recording = sd.playrec(
                samples,
                samplerate=self.cfg.sample_rate,
                channels=self.cfg.input_channels,
                dtype="float32",
                device=self.cfg.device,
                blocking=True,
            )
            sd.wait()
        return recording[:, 0].copy()