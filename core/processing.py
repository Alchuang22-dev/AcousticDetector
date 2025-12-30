# core/processing.py
from __future__ import annotations
from dataclasses import dataclass
import time
import numpy as np
from scipy.signal import correlate, find_peaks, butter, sosfilt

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
    

class KalmanFilter:
    def __init__(self, R: float = 2.0, Q: float = 0.5, initial_value: float = 0.0):
        self.x = np.array([[initial_value], [0.0]])
        self.P = np.eye(2) * 10.0
        self.R = R
        self.Q = np.eye(2) * Q
        self.H = np.array([[1.0, 0.0]])
        self.last_time = time.time()

    def filter(self, z: float) -> float:
        current_time = time.time()
        dt = current_time - self.last_time
        if dt <= 0:
            dt = 0.01
        self.last_time = current_time

        # Predict
        F = np.array([[1.0, dt], [0.0, 1.0]])
        self.x = F @ self.x
        self.P = F @ self.P @ F.T + self.Q

        # Update
        y = z - self.H @ self.x
        S = self.H @ self.P @ self.H.T + self.R
        K = self.P @ self.H.T @ np.linalg.inv(S)
        self.x = self.x + K * y
        self.P = (np.eye(2) - K @ self.H) @ self.P

        return float(self.x[0, 0])


def _slice_window(data: np.ndarray, fs: int, window) -> tuple[np.ndarray, int]:
    start = max(0, int(window.start * fs))
    end = min(len(data), int(window.end * fs))
    if end - start <= 0:
        raise ValueError("Invalid detection window, please check config.")
    return data[start:end], start


def apply_bandpass_filter(
    data: np.ndarray, 
    fs: int, 
    lowcut: float = 1000.0, 
    highcut: float = 8000.0, 
    order: int = 4
) -> np.ndarray:
    nyq = 0.5 * fs
    low = lowcut / nyq
    high = highcut / nyq
    if low <= 0: low = 0.001
    if high >= 1: high = 0.999
    
    sos = butter(order, [low, high], btype='band', output='sos')
    filtered = sosfilt(sos, data)
    return filtered


def normalize_signal(data: np.ndarray) -> np.ndarray:
    max_val = np.max(np.abs(data))
    if max_val > 1.0:
        print(f"  [Info] Signal clipping detected (max={max_val:.2f}), normalizing...")
        return data / max_val
    return data
  
  
def _quadratic_interpolation(data: np.ndarray, idx: int) -> float:
    if idx <= 0 or idx >= len(data) - 1:
        return float(idx)

    alpha = data[idx - 1]
    beta = data[idx]
    gamma = data[idx + 1]

    denominator = alpha - 2 * beta + gamma
    if abs(denominator) < 1e-9:
        return float(idx)

    p = 0.5 * (alpha - gamma) / denominator
    return idx + p


def detect_chirp(
    recording: np.ndarray,
    template: np.ndarray,
    fs: int,
    window,
    threshold: float = 0.15,
) -> DetectionResult:
    # 1. Slice the recording according to the given window
    segment, offset = _slice_window(recording, fs, window)
    
    N = len(template)
    M = len(segment)
    if M < N:
        print(f"  [Warn] Segment length {M} < Template length {N} in window {window.start}-{window.end}")
        return DetectionResult(0.0, 0.0, 0)

    # 2. Compute cross-correlation (mode='valid' gives length M - N + 1)
    corr = correlate(segment, template, mode="valid")

    # 3. Compute local energy for NCC normalization
    segment_sq = segment ** 2
    window_ones = np.ones(N)
    local_energy_sq = correlate(segment_sq, window_ones, mode="valid")
    local_energy = np.sqrt(np.maximum(local_energy_sq, 1e-10))
    template_energy = np.sqrt(np.sum(template ** 2))

    # 4. Normalize to get NCC
    ncc = corr / (local_energy * template_energy + 1e-10)
    abs_ncc = np.abs(ncc)

    # 5. Find peak in NCC
    peak_idx = int(np.argmax(abs_ncc))
    peak_val = float(abs_ncc[peak_idx])

    # Threshold check
    if peak_val < threshold:
        print(f"  [Warn] Peak value {peak_val:.3f} < threshold {threshold}")

    # 6. Parabolic interpolation for sub-sample precision
    refined_idx = float(peak_idx)
    if 0 < peak_idx < len(abs_ncc) - 1:
        y0 = abs_ncc[peak_idx - 1]
        y1 = abs_ncc[peak_idx]
        y2 = abs_ncc[peak_idx + 1]
        denom = 2 * (y0 - 2 * y1 + y2)
        if abs(denom) > 1e-9:
            delta = (y0 - y2) / denom
            refined_idx = peak_idx + delta

    # Convert index to time
    final_time = (offset + refined_idx) / fs
    
    print(f"  Detection: win={window.start}-{window.end}s, "
          f"t={final_time:.4f}s, NCC={peak_val:.3f}")
    
    return DetectionResult(
        time_sec=final_time, 
        snr=peak_val, 
        peak_index=offset + int(refined_idx)
    )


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
        
    print(f"--- Analyzing Round ({role.upper()}) ---")
    
    clean_recording = apply_bandpass_filter(
        recording, 
        audio_cfg.sample_rate, 
        lowcut=1000.0, 
        highcut=8000.0
    )
    clean_recording = normalize_signal(clean_recording)

    tpl_self = templates[0] if role == ROLE_ANCHOR else templates[0]
    tpl_remote = templates[1] if role == ROLE_ANCHOR else templates[1]

    print(f"  > Searching SELF in {self_win.start}-{self_win.end}s...")
    self_det = detect_chirp(recording, tpl_self, audio_cfg.sample_rate, self_win, proc_cfg.correlation_threshold)
    
    print(f"  > Searching REMOTE in {remote_win.start}-{remote_win.end}s...")
    remote_det = detect_chirp(recording, tpl_remote, audio_cfg.sample_rate, remote_win, proc_cfg.correlation_threshold)

    # Anchor Delta = t_rx_from_target - t_rx_from_self
    # Target Delta = t_rx_from_self - t_rx_from_anchor
    if role == ROLE_ANCHOR:
        delta = remote_det.time_sec - self_det.time_sec
    else:
        delta = self_det.time_sec - remote_det.time_sec
    
    print(f"  > Result: Delta = {delta:.6f} s")
    print("-----------------------------------")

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
    corr_anchor_delta = anchor_delta + calib.anchor_system_delay
    corr_target_delta = target_delta + calib.target_system_delay

    diff = corr_anchor_delta - corr_target_delta
    
    dist_raw = 0.5 * calib.sound_speed * diff
    offset = 0.5 * (calib.d_aa + calib.d_bb)
    final_dist = dist_raw + offset
    
    print(f"[Dist Calc] AnchDelta={anchor_delta:.6f} - TgtDelta={target_delta:.6f} = {diff:.6f}s")
    print(f"[Dist Calc] RawDist={dist_raw:.3f}m, Offset={offset:.3f}m -> Final={final_dist:.3f}m")
    
    return final_dist