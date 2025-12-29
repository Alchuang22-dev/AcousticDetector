"""
# Anchor side
python experiments/experiment_runner.py --role anchor --peer-ip 192.168.1.23 --rounds 20 --tag distance_2m
# Target side
python experiments/experiment_runner.py --role target --peer-ip 192.168.1.45
"""
import sys
import argparse
import time
import threading
import signal
from statistics import mean, pstdev
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent))

from core.config import (
    audio as audio_cfg,
    processing as proc_cfg,
    calibration as calib_cfg,
    logging as log_cfg,
    network as net_cfg,
    ROLE_ANCHOR,
    ROLE_TARGET,
)
from core.signal_design import build_signal_bank
from core.measurement import MeasurementEngine, DistanceSolver
from core.processing import RoundAnalysis
from core.data_logger import MeasurementLogger
from core.network import UDPJsonEndpoint
from core.utils import RoundFuture, get_local_ip


def _validate_ip(ip: str) -> str:
    parts = ip.split(".")
    if len(parts) != 4 or not all(p.isdigit() and 0 <= int(p) <= 255 for p in parts):
        raise ValueError(f"Invalid IP address: {ip}")
    return ip


class AnchorBatchRunner:
    def __init__(self, args: argparse.Namespace) -> None:
        self.peer_ip = _validate_ip(args.peer_ip)
        self.rounds = args.rounds
        self.tag = args.tag
        self.guard = args.start_guard or net_cfg.start_guard
        self.timeout = args.timeout or net_cfg.round_timeout
        self.local_ip = get_local_ip()

        self.logger = MeasurementLogger(log_cfg)
        signals = build_signal_bank(audio_cfg, proc_cfg)
        self.engine = MeasurementEngine(
            role=ROLE_ANCHOR,
            audio_cfg=audio_cfg,
            proc_cfg=proc_cfg,
            calib_cfg=calib_cfg,
            signal_bank=signals,
            logger=self.logger,
        )
        self.solver = DistanceSolver(calib_cfg, logger=self.logger)

        self.endpoint = UDPJsonEndpoint(
            local_port=net_cfg.anchor_listen_port,
            peer_ip=self.peer_ip,
            peer_port=net_cfg.target_listen_port,
        )
        self.pending: dict[int, RoundFuture] = {}
        self.endpoint.add_handler(self._on_packet)

        print("=" * 60)
        print(f"[ANCHOR] Local IP: {self.local_ip}:{net_cfg.anchor_listen_port}")
        print(f"[ANCHOR] Target IP: {self.peer_ip}:{net_cfg.target_listen_port}")
        print(f"[ANCHOR] Total rounds: {self.rounds}, Tag: {self.tag}")
        print("=" * 60)

    def _on_packet(self, payload: dict) -> None:
        if payload.get("type") != "round_result":
            return
        rid = payload.get("round")
        future = self.pending.get(rid)
        if future:
            future.set(payload)

    def run(self) -> None:
        distances = []
        for rid in range(1, self.rounds + 1):
            print(f"\n[ANCHOR] >>> Round {rid} <<<")
            fut = RoundFuture()
            self.pending[rid] = fut
            self.endpoint.send({"type": "round_start", "round": rid, "tag": self.tag})
            time.sleep(self.guard)

            try:
                anchor_res = self.engine.run_round(rid, notes=self.tag)
                print(
                    f"[ANCHOR] Δ_anchor={anchor_res.delta:.6f}s "
                    f"SNR={anchor_res.snr_self:.1f}/{anchor_res.snr_remote:.1f}"
                )
            except Exception as exc:
                print(f"[ANCHOR] Audio error: {exc}")
                break

            payload = fut.wait(timeout=self.timeout)
            if not payload:
                print("[ANCHOR] Target response timeout, skipping this round.")
                continue

            target_res = RoundAnalysis(
                role=ROLE_TARGET,
                t_self=payload["t_self"],
                t_remote=payload["t_remote"],
                delta=payload["delta"],
                snr_self=payload["snr_self"],
                snr_remote=payload["snr_remote"],
            )
            print(
                f"[ANCHOR] Received Δ_target={target_res.delta:.6f}s "
                f"SNR={target_res.snr_self:.1f}/{target_res.snr_remote:.1f}"
            )

            distance = self.solver.solve(rid, anchor_res, target_res, notes=self.tag)
            distances.append(distance)
            print(f"[ANCHOR] Round {rid} distance = {distance:.3f} m")

            time.sleep(0.3)

        if distances:
            avg = mean(distances)
            std = pstdev(distances) if len(distances) > 1 else 0.0
            print("\n========== Batch Summary (Anchor) ==========")
            print(f"Valid samples: {len(distances)}")
            print(f"Mean distance: {avg:.3f} m")
            print(f"Std deviation: {std:.3f} m")
        else:
            print("\n[ANCHOR] No valid distance samples recorded.")

        self.logger.close()
        self.endpoint.close()


class TargetBatchRunner:
    def __init__(self, args: argparse.Namespace) -> None:
        self.peer_ip = _validate_ip(args.peer_ip)
        self.local_ip = get_local_ip()

        self.logger = MeasurementLogger(log_cfg)
        signals = build_signal_bank(audio_cfg, proc_cfg)
        self.engine = MeasurementEngine(
            role=ROLE_TARGET,
            audio_cfg=audio_cfg,
            proc_cfg=proc_cfg,
            calib_cfg=calib_cfg,
            signal_bank=signals,
            logger=self.logger,
        )

        self.endpoint = UDPJsonEndpoint(
            local_port=net_cfg.target_listen_port,
            peer_ip=self.peer_ip,
            peer_port=net_cfg.anchor_listen_port,
        )
        self.endpoint.add_handler(self._on_packet)
        self.stop_event = threading.Event()

        print("=" * 60)
        print(f"[TARGET] Local IP: {self.local_ip}:{net_cfg.target_listen_port}")
        print(f"[TARGET] Anchor IP: {self.peer_ip}:{net_cfg.anchor_listen_port}")
        print("[TARGET] Ready. Waiting for round_start commands...")
        print("=" * 60)

    def _on_packet(self, payload: dict) -> None:
        if payload.get("type") != "round_start":
            return
        rid = payload.get("round", -1)
        threading.Thread(target=self._run_round, args=(rid,), daemon=True).start()

    def _run_round(self, rid: int) -> None:
        print(f"\n[TARGET] <<< Round {rid} >>>")
        try:
            result = self.engine.run_round(rid)
        except Exception as exc:
            print(f"[TARGET] Audio error: {exc}")
            return

        print(
            f"[TARGET] Δ_target={result.delta:.6f}s "
            f"SNR={result.snr_self:.1f}/{result.snr_remote:.1f}"
        )
        self.endpoint.send(
            {
                "type": "round_result",
                "round": rid,
                "delta": result.delta,
                "t_self": result.t_self,
                "t_remote": result.t_remote,
                "snr_self": result.snr_self,
                "snr_remote": result.snr_remote,
            }
        )
        print(f"[TARGET] round_result sent for Round {rid}")

    def run(self) -> None:
        def _handle_sig(sig, frame):
            print("\n[TARGET] Termination signal received. Cleaning up...")
            self.stop_event.set()

        signal.signal(signal.SIGINT, _handle_sig)
        signal.signal(signal.SIGTERM, _handle_sig)

        while not self.stop_event.is_set():
            time.sleep(0.2)

        self.logger.close()
        self.endpoint.close()
        print("[TARGET] Shutdown complete.")

def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser()
    parser.add_argument("--role", choices=[ROLE_ANCHOR, ROLE_TARGET], required=True)
    parser.add_argument("--peer-ip", required=True, help="Peer device IP address")
    parser.add_argument(
        "--rounds", type=int, default=5, help="Total rounds (anchor role only)"
    )
    parser.add_argument("--tag", type=str, default="batch", help="CSV tag/label")
    parser.add_argument(
        "--start-guard",
        type=float,
        default=None,
        help="Seconds the anchor waits after sending round_start",
    )
    parser.add_argument(
        "--timeout",
        type=float,
        default=None,
        help="Seconds the anchor waits for round_result",
    )
    return parser.parse_args()


def main() -> None:
    args = parse_args()
    if args.role == ROLE_ANCHOR:
        runner = AnchorBatchRunner(args)
    else:
        runner = TargetBatchRunner(args)
    runner.run()


if __name__ == "__main__":
    main()