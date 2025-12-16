# experiments/experiment_runner.py
"""
用法示例：
python experiments/experiment_runner.py --role anchor --rounds 10 --tag distance_2m
"""
import argparse
import time
import numpy as np
from pathlib import Path

from core.config import (
    audio as audio_cfg,
    processing as proc_cfg,
    calibration as calib_cfg,
    logging as log_cfg,
    ROLE_ANCHOR,
    ROLE_TARGET,
)
from core.signal_design import build_signal_bank
from core.measurement import MeasurementEngine
from core.data_logger import MeasurementLogger


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--role", choices=[ROLE_ANCHOR, ROLE_TARGET], required=True)
    parser.add_argument("--rounds", type=int, default=5)
    parser.add_argument("--tag", type=str, default="manual")
    args = parser.parse_args()

    logger = MeasurementLogger(log_cfg)
    signals = build_signal_bank(audio_cfg, proc_cfg)
    engine = MeasurementEngine(
        role=args.role,
        audio_cfg=audio_cfg,
        proc_cfg=proc_cfg,
        calib_cfg=calib_cfg,
        signal_bank=signals,
        logger=logger,
    )

    deltas = []
    for i in range(args.rounds):
        print(f"running round {i+1}/{args.rounds}")
        result = engine.run_round(i + 1, notes=args.tag)
        deltas.append(result.delta)
        time.sleep(0.5)

    print(f"{args.role} mean Δ: {np.mean(deltas):.6f} s, var: {np.var(deltas):.2e}")
    logger.close()


if __name__ == "__main__":
    main()