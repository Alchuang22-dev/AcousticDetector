# core/processing.py
from __future__ import annotations
from dataclasses import dataclass
import numpy as np
from scipy.signal import correlate

from .config import (
    ROLE_ANCHOR,
    ROLE_TARGET,
    ProcessingConfig,
    AudioConfig,
    CalibrationConfig,
)


@dataclass
class DetectionResult:
    time_sec: float
    snr: float
    peak_index: int


def _slice_window(data: np.ndarray, fs: int, window) -> tuple[np.ndarray, int]:
    start = max(0, int(window.start * fs))
    end = min(len(data), int(window.end * fs))
    if end - start <= 0:
        raise ValueError("Invalid detection window, please check config.")
    return data[start:end], start


def detect_chirp(
    recording: np.ndarray,
    template: np.ndarray,
    fs: int,
    window,
    eps: float = 1e-9,
) -> DetectionResult:
    segment, offset = _slice_window(recording, fs, window)
    corr = correlate(segment, template, mode="valid")
    energy = np.linalg.norm(template) * np.linalg.norm(segment) + eps
    norm_corr = corr / energy * len(template)
    peak_idx = int(np.argmax(norm_corr))
    peak_val = float(norm_corr[peak_idx])
    noise_floor = float(np.std(norm_corr))
    snr = peak_val / (noise_floor + eps)
    time_sec = (offset + peak_idx) / fs
    
    # Debug logging
    print(f"  Detection: window={window.start:.2f}-{window.end:.2f}s, "
          f"peak_time={time_sec:.4f}s, SNR={snr:.1f}")
    
    return DetectionResult(time_sec=time_sec, snr=snr, peak_index=offset + peak_idx)


@dataclass
class RoundAnalysis:
    role: str
    t_self: float
    t_remote: float
    delta: float
    snr_self: float
    snr_remote: float


def analyze_round(
    role: str,
    recording: np.ndarray,
    templates: tuple[np.ndarray, np.ndarray],
    audio_cfg: AudioConfig,
    proc_cfg: ProcessingConfig,
) -> RoundAnalysis:
    if role == ROLE_ANCHOR:
        self_win = proc_cfg.anchor_self_window
        remote_win = proc_cfg.anchor_remote_window
    else:
        self_win = proc_cfg.target_self_window
        remote_win = proc_cfg.target_remote_window

    self_det = detect_chirp(recording, templates[0], audio_cfg.sample_rate, self_win)
    remote_det = detect_chirp(recording, templates[1], audio_cfg.sample_rate, remote_win)

    if role == ROLE_ANCHOR:
        delta = remote_det.time_sec - self_det.time_sec
    else:
        delta = self_det.time_sec - remote_det.time_sec

    return RoundAnalysis(
        role=role,
        t_self=self_det.time_sec,
        t_remote=remote_det.time_sec,
        delta=delta,
        snr_self=self_det.snr,
        snr_remote=remote_det.snr,
    )


def compute_distance(
    anchor_delta: float,
    target_delta: float,
    calib: CalibrationConfig,
) -> float:
    """依据 D = c/2 * ((tA3 - tA1) - (tB3 - tB1)) + (dAA + dBB)/2"""
    return 0.5 * calib.sound_speed * (anchor_delta - target_delta) + 0.5 * (
        calib.d_aa + calib.d_bb
    )