# core/processing.py
from __future__ import annotations
from dataclasses import dataclass
import numpy as np
from scipy.signal import correlate, find_peaks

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
  
  
def _quadratic_interpolation(data: np.ndarray, idx: int) -> float:
    # 边界检查
    if idx <= 0 or idx >= len(data) - 1:
        return float(idx)

    alpha = data[idx - 1]
    beta = data[idx]
    gamma = data[idx + 1]

    # 防止分母为0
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
    eps: float = 1e-9,
) -> DetectionResult:
    segment, offset = _slice_window(recording, fs, window)
    corr = correlate(segment, template, mode="valid")
    energy = np.linalg.norm(template) * np.linalg.norm(segment) + eps
    norm_corr = corr / energy * len(template)
    abs_corr = np.abs(norm_corr)
    
    peaks, properties = find_peaks(abs_corr, height=0.0, distance=20)
    peak_idx = 0
    peak_val = 0.0

    if len(peaks) > 0:
        # 获取所有峰值的高度
        heights = properties['peak_heights']
        global_max_height = np.max(heights)
        
        # 认为直达波的强度至少应达到最强反射波的 60%，否则视为噪声。
        threshold = global_max_height * 0.60
        
        # 筛选出所有“足够强”的峰值
        candidate_indices = peaks[heights >= threshold]
        
        # 选择最早的那个峰值 (最小索引)
        peak_idx = candidate_indices[0]
        peak_val = float(abs_corr[peak_idx])
    else:
        # 如果找不到峰值（极端情况），回退到简单的 argmax
        peak_idx = int(np.argmax(abs_corr))
        peak_val = float(abs_corr[peak_idx])
        
    # 4. 亚采样插值 (Sub-sample refinement)
    refined_idx = _quadratic_interpolation(abs_corr, peak_idx)
    
    noise_floor = float(np.std(abs_corr))
    snr = peak_val / (noise_floor + eps)
    time_sec = (offset + refined_idx) / fs
    
    # Debug logging
    print(f"  Detection: window={window.start:.2f}-{window.end:.2f}s, "
          f"peak_time={time_sec:.4f}s, SNR={snr:.1f}")
    
    return DetectionResult(time_sec=time_sec, snr=snr, peak_index=offset + refined_idx)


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

    print(f"  > Searching SELF in {self_win.start}-{self_win.end}s...")
    self_det = detect_chirp(recording, templates[0], audio_cfg.sample_rate, self_win)
    
    print(f"  > Searching REMOTE in {remote_win.start}-{remote_win.end}s...")
    remote_det = detect_chirp(recording, templates[1], audio_cfg.sample_rate, remote_win)

    # Anchor Delta = t_rx_from_target - t_rx_from_self
    # Target Delta = t_rx_from_self - t_rx_from_anchor
    if role == ROLE_ANCHOR:
        delta = remote_det.time_sec - self_det.time_sec
        calc_str = f"{remote_det.time_sec:.6f} (remote) - {self_det.time_sec:.6f} (self)"
    else:
        delta = self_det.time_sec - remote_det.time_sec
        calc_str = f"{self_det.time_sec:.6f} (self) - {remote_det.time_sec:.6f} (remote)"
    
    print(f"  > Result: Delta = {delta:.6f} s")
    print(f"  > Formula: {calc_str}")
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
    """依据 D = c/2 * ((tA3 - tA1) - (tB3 - tB1)) + (dAA + dBB)/2"""
    diff = anchor_delta - target_delta
    dist_raw = 0.5 * calib.sound_speed * diff
    offset = 0.5 * (calib.d_aa + calib.d_bb)
    final_dist = dist_raw + offset
    
    print(f"[Dist Calc] AnchDelta={anchor_delta:.6f} - TgtDelta={target_delta:.6f} = {diff:.6f}s")
    print(f"[Dist Calc] RawDist={dist_raw:.3f}m, Offset={offset:.3f}m -> Final={final_dist:.3f}m")
    
    return final_dist