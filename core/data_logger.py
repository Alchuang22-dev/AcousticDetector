# core/data_logger.py
from __future__ import annotations
import csv
from datetime import datetime
from pathlib import Path
import numpy as np
import soundfile as sf

from .config import LoggerConfig, DATA_DIR


class MeasurementLogger:
    def __init__(self, cfg: LoggerConfig) -> None:
        self.cfg = cfg
        self.cfg.wave_dir.mkdir(exist_ok=True, parents=True)
        self._file = open(self.cfg.csv_path, "a", newline="", encoding="utf-8")
        self._writer = csv.DictWriter(
            self._file,
            fieldnames=[
                "timestamp",
                "role",
                "round_id",
                "distance_m",
                "delta_self",
                "delta_remote",
                "snr_self",
                "snr_remote",
                "notes",
            ],
        )
        if self.cfg.csv_path.stat().st_size == 0:
            self._writer.writeheader()

    def append(
        self,
        role: str,
        round_id: int,
        distance: float,
        delta_self: float,
        delta_remote: float,
        snr_self: float,
        snr_remote: float,
        notes: str = "",
    ) -> None:
        self._writer.writerow(
            {
                "timestamp": datetime.now().isoformat(timespec="seconds"),
                "role": role,
                "round_id": round_id,
                "distance_m": f"{distance:.4f}",
                "delta_self": f"{delta_self:.6f}",
                "delta_remote": f"{delta_remote:.6f}",
                "snr_self": f"{snr_self:.2f}",
                "snr_remote": f"{snr_remote:.2f}",
                "notes": notes,
            }
        )
        self._file.flush()

    def dump_wave(
        self,
        role: str,
        round_id: int,
        waveform: np.ndarray,
        sample_rate: int,
    ) -> None:
        if not self.cfg.save_wave:
            return
        filename = self.cfg.wave_dir / f"{role}_round_{round_id:04d}.wav"
        sf.write(filename, waveform, samplerate=sample_rate)

    def close(self) -> None:
        self._file.close()