# core/signal_design.py
from dataclasses import dataclass
import numpy as np
from scipy.signal import chirp, windows

from .config import AudioConfig, ProcessingConfig, ROLE_ANCHOR, ROLE_TARGET


@dataclass
class SignalBank:
    sample_rate: int
    chirp_duration: float
    anchor_band: tuple[float, float]
    target_band: tuple[float, float]
    # taper_alpha: float
    gain: float

    def __post_init__(self) -> None:
        self.anchor_chirp = self._build_chirp(self.anchor_band)
        self.target_chirp = self._build_chirp(self.target_band)

    def _build_chirp(self, band: tuple[float, float]) -> np.ndarray:
        n_samples = int(self.sample_rate * self.chirp_duration)
        t = np.linspace(0, self.chirp_duration, n_samples, endpoint=False)
        win = np.hanning(n_samples)
        wave = chirp(
            t,
            f0=band[0],
            f1=band[1],
            t1=self.chirp_duration,
            method="linear",
        )
        wave = wave / np.max(np.abs(wave))
        return (wave * win * self.gain).astype(np.float32)

    def build_playback_wave(self, role: str, cfg: AudioConfig) -> np.ndarray:
        total_samples = int(cfg.sample_rate * cfg.round_duration)
        playback = np.zeros((total_samples,), dtype=np.float32)
        chirp = self.anchor_chirp if role == ROLE_ANCHOR else self.target_chirp
        offset = cfg.anchor_emit_offset if role == ROLE_ANCHOR else cfg.target_emit_offset
        start = int(offset * cfg.sample_rate)
        end = start + len(chirp)
        if end >= total_samples:
            raise ValueError("chirp offset exceeds round duration, adjust config.")
        playback[start:end] += chirp
        return playback

    def get_templates(self, role: str) -> tuple[np.ndarray, np.ndarray]:
        if role == ROLE_ANCHOR:
            return self.anchor_chirp, self.target_chirp
        return self.target_chirp, self.anchor_chirp


def build_signal_bank(audio_cfg: AudioConfig, proc_cfg: ProcessingConfig) -> SignalBank:
    return SignalBank(
        sample_rate=audio_cfg.sample_rate,
        chirp_duration=audio_cfg.chirp_duration,
        anchor_band=proc_cfg.anchor_band,
        target_band=proc_cfg.target_band,
        # taper_alpha=proc_cfg.taper_alpha,
        gain=audio_cfg.playback_gain,
    )