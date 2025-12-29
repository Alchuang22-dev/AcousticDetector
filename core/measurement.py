# core/measurement.py
from __future__ import annotations
from dataclasses import dataclass
from typing import Optional
import numpy as np

from .config import (
    ROLE_ANCHOR,
    ROLE_TARGET,
    AudioConfig,
    ProcessingConfig,
    CalibrationConfig,
)
from .signal_design import SignalBank
from .audio_io import AudioFrontEnd
from .processing import analyze_round, compute_distance, RoundAnalysis
from .data_logger import MeasurementLogger


@dataclass
class MeasurementEngine:
    role: str
    audio_cfg: AudioConfig
    proc_cfg: ProcessingConfig
    calib_cfg: CalibrationConfig
    signal_bank: SignalBank
    logger: Optional[MeasurementLogger] = None

    def __post_init__(self) -> None:
        self.front_end = AudioFrontEnd(self.audio_cfg)
        self.templates = self.signal_bank.get_templates(self.role)

    def run_round(self, round_id: int, notes: str = "") -> RoundAnalysis:
        playback = self.signal_bank.build_playback_wave(self.role, self.audio_cfg)
        recording = self.front_end.play_and_record(playback)
        analysis = analyze_round(
            self.role,
            recording,
            self.templates,
            self.audio_cfg,
            self.proc_cfg,
        )
        if self.logger:
            self.logger.dump_wave(
                self.role, round_id, recording, self.audio_cfg.sample_rate
            )
        return analysis


@dataclass
class DistanceSolver:
    calib_cfg: CalibrationConfig
    logger: Optional[MeasurementLogger] = None

    def solve(
        self,
        round_id: int,
        anchor_result: RoundAnalysis,
        target_result: RoundAnalysis,
        notes: str = "",
    ) -> float:
        distance = compute_distance(
            anchor_delta=anchor_result.delta,
            target_delta=target_result.delta,
            calib=self.calib_cfg,
        )
        if self.logger:
            self.logger.append(
                role="anchor",
                round_id=round_id,
                distance=distance,
                delta_self=anchor_result.delta,
                delta_remote=target_result.delta,
                snr_self=anchor_result.snr_self,
                snr_remote=target_result.snr_remote,
                notes=notes,
            )
        return distance