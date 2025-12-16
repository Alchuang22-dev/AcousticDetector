# anchor_app/controller.py
from __future__ import annotations

import csv
import socket
import time
from typing import List
from dataclasses import asdict

from PySide6 import QtCore

from core.config import AudioConfig, ProbeConfig, ScenarioConfig
from core.processing_pipeline import ProcessingPipeline
from core.messaging import MessagingClient
from core.models import RangingResult
from core.protocol.messages import DetectionReportMessage
from core.protocol.session_state import SessionState
from core.protocol.scheduler import CycleScheduler
from core.ranging_algorithms.beepbeep_like import BeepBeepLikeAlgorithm


class AnchorController:
    """
    Anchor business logic: manage pipeline, messaging, UI wiring, and scheduling.
    """

    def __init__(self, ui):
        self.ui = ui
        self.pipeline = ProcessingPipeline(
            role="anchor",
            audio_cfg=AudioConfig(),
            probe_cfg=ProbeConfig(),
            scenario_cfg=ScenarioConfig(name="open_space"),
        )
        # Temporary: relax quality gate to validate end-to-end ranging on low-SNR setups.
        self.pipeline.quality_cfg.min_peak_ratio = 1.1
        print(f"[Anchor] quality gate min_peak_ratio set to {self.pipeline.quality_cfg.min_peak_ratio}")
        self.pipeline.on_new_result = self.on_new_result

        self.messaging = MessagingClient(is_server=True, port=50001)
        self.ui.set_controller(self)

        self.measure_timer = QtCore.QTimer()
        self.measure_timer.timeout.connect(self.run_single_measurement)
        self.history: List[RangingResult] = []
        self._init_ui()
        self.session_state = SessionState(session_id="anchor_session", role="anchor")
        self.scheduler = CycleScheduler(role="anchor")
        self.ranging_algo = BeepBeepLikeAlgorithm()

    def _init_ui(self) -> None:
        algos = ["beepbeep_like", "two_way_tof", "doppler_tracking"]
        self.ui.populate_algorithms(algos)
        self.refresh_audio_devices()
        self.update_local_ips()

    # === Lifecycle === #
    def start(self) -> None:
        self.messaging.on_message = self._handle_message_threadsafe
        self.messaging.on_disconnect = self.on_disconnect
        self.start_messaging("0.0.0.0", self.messaging.port)
        self.update_local_ips()
        self._connected_ip = None

    def start_messaging(self, host: str, port: int) -> None:
        self.messaging.host = host
        self.messaging.port = port
        self.messaging.start()
        self.ui.set_connection_status("listening")
        print(f"[Anchor] start_messaging host={host} port={port}")
        self.update_local_ips()
        # send initial schedule if connected
        self.send_cycle_schedule()

    # === Messaging callbacks === #
    def _handle_message_threadsafe(self, data: dict) -> None:
        QtCore.QTimer.singleShot(0, lambda d=data: self.on_message(d))

    def on_message(self, data: dict) -> None:
        msg_type = data.get("type")
        if msg_type == "ranging_result":
            payload = data.get("payload", {})
            dist = payload.get("distance_m")
            quality = payload.get("quality", 0.0)
            if dist is not None:
                if quality >= 0.5 and self.messaging.is_connected():
                    self.ui.update_distance_display(dist, quality)
                    self.ui.add_history_item(dist, quality)
        elif msg_type == "detection_report":
            payload = data.get("payload", {})
            self.handle_remote_detection(payload)

    # === Measurement === #
    def run_single_measurement(self) -> None:
        if not self.messaging.is_connected():
            print("[Anchor] skip measurement: not connected")
            return
        print(
            f"[Anchor] run_single_measurement cycle={self.session_state.current_cycle_id} "
            f"sr={self.pipeline.audio_cfg.sample_rate} "
            f"play_dev={self.pipeline.audio_cfg.playback_device} rec_dev={self.pipeline.audio_cfg.record_device}"
        )
        self.session_state.mark_failed_if_overdue(time.monotonic())
        self.apply_ui_settings()
        bw = self.pipeline.beacon_waveform
        if bw:
            self.ui.update_tx_info(
                f"Beacon ID: {bw.beacon_id}\n"
                f"Samples: {len(bw.samples)} | Duration: {bw.duration_s:.3f}s\n"
                f"Sample rate: {bw.sample_rate} | Carrier: {self.pipeline.beacon_cfg.carrier_freq} Hz\n"
                f"Amplitude: {self.pipeline.beacon_cfg.amplitude}"
            )
            self._update_waveform_images(tx_samples=bw.samples, tx_sr=bw.sample_rate, rx_samples=None, rx_sr=None)
        result = self.pipeline.run_single_ranging_cycle_anchor()
        if result:
            self.history.append(result)
            self.ui.add_history_item(result.distance_m, result.quality)
            if len(self.history) >= 2:
                disp = self.history[-1].distance_m - self.history[-2].distance_m
                self.ui.update_displacement_display(disp)
            if result.quality >= 0.5:
                self.messaging.send_ranging_result(result)
            else:
                print(f"[Anchor] low quality result={result.quality}, distance={result.distance_m}")
        else:
            print("[Anchor] pipeline returned no ranging result")
        rec = self.pipeline.last_recording
        if rec:
            self.ui.update_rx_info(
                f"Recorded samples: {len(rec.samples)} | Duration: {len(rec.samples)/rec.sample_rate:.3f}s\n"
                f"Sample rate: {rec.sample_rate}\n"
                f"Role: {rec.device_role}"
            )
            self._update_waveform_images(tx_samples=None, tx_sr=None, rx_samples=rec.samples, rx_sr=rec.sample_rate)

        # Send detection report for fusion
        self.send_local_detection_report()
        # move to next cycle for next run
        self.session_state.current_cycle_id += 1
        self.send_cycle_schedule()

    def start_measurement_loop(self) -> None:
        hz = max(1, int(self.ui.spin_refresh.value()))
        interval_ms = int(1000 / hz)
        self.measure_timer.start(interval_ms)

    def stop_measurement_loop(self) -> None:
        self.measure_timer.stop()
        self.ui.update_distance_display(float("nan"), float("nan"))
        try:
            self.messaging.stop()
        except Exception:
            pass
        self.ui.set_connection_status("idle")

    def on_disconnect(self) -> None:
        self.measure_timer.stop()
        self.ui.set_connection_status("idle")
        self.ui.update_distance_display(float("nan"), float("nan"))
        self._connected_ip = None

    def run_health_check(self) -> None:
        self.apply_ui_settings()
        result = self.pipeline.run_single_ranging_cycle_anchor()
        if result:
            self.ui.update_distance_display(result.distance_m, result.quality)
            self.ui.add_history_item(result.distance_m, result.quality)
        rec = self.pipeline.last_recording
        if rec:
            self.ui.update_rx_info(
                f"Recorded samples: {len(rec.samples)} | Duration: {len(rec.samples)/rec.sample_rate:.3f}s\n"
                f"Sample rate: {rec.sample_rate}\n"
                f"Role: {rec.device_role}"
            )
            self._update_waveform_images(tx_samples=None, tx_sr=None, rx_samples=rec.samples, rx_sr=rec.sample_rate)
        self.send_local_detection_report()

    def play_test_beacon(self) -> None:
        """
        Play a single beacon to verify the speaker/output chain without networking.
        """
        try:
            self.apply_ui_settings()
            self.pipeline.audio.open()
            self.pipeline.init_beacon()
            bw = self.pipeline.beacon_waveform
            if not bw:
                print("[Anchor] play_test_beacon: no beacon waveform")
                return
            try:
                import sounddevice as sd  # type: ignore
                print(f"[Anchor] play_test_beacon default devices out/in: {sd.default.device}")
            except Exception as exc:
                print(f"[Anchor] play_test_beacon cannot inspect devices: {exc}")
            print(
                f"[Anchor] play_test_beacon carrier={self.pipeline.beacon_cfg.carrier_freq} "
                f"amp={self.pipeline.beacon_cfg.amplitude} "
                f"len={len(bw.samples)} dur={bw.duration_s:.3f}s play_dev={self.pipeline.audio_cfg.playback_device}"
            )
            self.pipeline.audio.play_blocking(bw.samples)
        except Exception as exc:
            print(f"[Anchor] play_test_beacon error: {exc}")
        finally:
            try:
                self.pipeline.audio.close()
            except Exception:
                pass

    def on_new_result(self, result: RangingResult) -> None:
        self.ui.update_distance_display(result.distance_m, result.quality)

    # === UI helpers === #
    def refresh_audio_devices(self) -> None:
        """
        [修改点]
        固定为系统默认设备，与 anchor_example.py 行为一致。
        UI 只显示“Default”，设备索引保持 None。
        """
        # Fixed to system defaults; still populate a minimal hint for UI consistency.
        # 我们只显示 Default 选项，用户即使选择其他选项，也会在 apply_ui_settings 中被覆盖为 None。
        self.ui.populate_devices(["Default"], ["Default"])

    def apply_ui_settings(self) -> None:
        # Use default system devices (align with anchor_example behavior)
        self.pipeline.audio_cfg.playback_device = None
        self.pipeline.audio_cfg.record_device = None
        self.pipeline.beacon_cfg.carrier_freq = float(self.ui.spin_carrier.value())
        self.pipeline.beacon_cfg.amplitude = float(self.ui.spin_amplitude.value())
        algo_name = self.ui.combo_algo.currentText()
        if algo_name == "beepbeep_like":
            self.ranging_algo = BeepBeepLikeAlgorithm()
        # TODO: extend for other algorithms
        self.pipeline.ranging_algorithm = self.ranging_algo

    def save_history_to_csv(self, path: str) -> None:
        with open(path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["timestamp", "distance_m", "quality", "algorithm"])
            for r in self.history:
                writer.writerow([r.timestamp, r.distance_m, r.quality, r.algorithm])

    def update_local_ips(self) -> None:
        ips = []
        # 1) gethostbyname (简单直取主机名对应 IP)
        try:
            addr = socket.gethostbyname(socket.gethostname())
            if "." in addr and not addr.startswith("127."):
                ips.append(addr)
        except Exception:
            pass
        # 2) 枚举地址
        try:
            for info in socket.getaddrinfo(socket.gethostname(), None):
                addr = info[4][0]
                if "." in addr and not addr.startswith("127."):
                    ips.append(addr)
        except Exception:
            pass
        # 3) 出口 IP
        try:
            s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
            s.connect(("8.8.8.8", 80))
            addr = s.getsockname()[0]
            s.close()
            if addr not in ips:
                ips.append(addr)
        except Exception:
            pass
        ips = sorted(set(ips))
        self.ui.set_local_ips(ips, self.messaging.port)

    def send_cycle_schedule(self) -> None:
        if not self.messaging.is_connected():
            return
        cid = self.scheduler.next_cycle_id()
        start_msg, emit_msg = self.scheduler.to_messages(
            session_id=self.session_state.session_id,
            cycle_id=cid,
            sender_role="anchor",
        )
        cs = self.session_state.get_or_create_cycle(cid)
        cs.status = "SCHEDULED"
        cs.deadline_monotonic = time.monotonic() + emit_msg.emit_after_ms / 1000.0 + 0.1
        self.session_state.current_cycle_id = cid
        self.messaging.send_cycle_messages(start_msg, emit_msg)
        print(
            f"[Anchor] send_cycle_schedule cid={cid} emit_after_ms={emit_msg.emit_after_ms} "
            f"session={self.session_state.session_id}"
        )
        self.ui.set_cycle_status(cid, cs.status)

    # === Detection fusion === #
    def send_local_detection_report(self) -> None:
        det = self.pipeline.last_detection
        if not det:
            return
        chosen = None
        if det.chosen_index is not None and 0 <= det.chosen_index < len(det.candidates):
            chosen = det.candidates[det.chosen_index]
        payload = {
            "session_id": self.session_state.session_id,
            "cycle_id": self.session_state.current_cycle_id,
            "beacon_id": det.beacon_id,
            "toa_sample_index": chosen.sample_index if chosen else None,
            "toa_time_offset_s": det.meta.get("onset_time_s"),
            "sample_rate": det.meta.get("sample_rate"),
            "algorithm": self.pipeline.ranging_algorithm.name,
            "quality_score": det.quality_score,
            "accepted": True,
            "quality_metrics": self._qm_to_dict(det.meta.get("quality_metrics")),
            "candidates": [
                {"sample_index": c.sample_index, "metric_value": c.metric_value}
                for c in det.candidates[:3]
            ],
            "tx_trigger_sample_index": None,
            "tx_trigger_time_s": None,
            "timestamp_monotonic_s": time.monotonic(),
        }
        print(
            f"[Anchor] send_local_detection_report cycle={payload['cycle_id']} "
            f"onset_s={payload['toa_time_offset_s']} quality={payload['quality_score']} "
            f"accepted={payload['accepted']} candidates={len(det.candidates)}"
        )
        self.messaging.send_detection_report(payload)

    def handle_remote_detection(self, payload: dict) -> None:
        cycle_id = payload.get("cycle_id", 0)
        if cycle_id < self.session_state.current_cycle_id:
            # out-of-order old packet; drop
            return
        if cycle_id > self.session_state.current_cycle_id:
            self.session_state.current_cycle_id = cycle_id
        cs = self.session_state.get_or_create_cycle(cycle_id)
        cs.remote_detection = DetectionReportMessage(
            msg_type="DETECTION_REPORT",
            session_id=payload.get("session_id", ""),
            cycle_id=cycle_id,
            sender_role="target",
            beacon_id=payload.get("beacon_id", 0),
            toa_sample_index=payload.get("toa_sample_index"),
            toa_time_offset_s=payload.get("toa_time_offset_s"),
            quality_score=payload.get("quality_score", 0.0),
            accepted=payload.get("accepted", False),
            sample_rate=payload.get("sample_rate"),
            algorithm=payload.get("algorithm"),
            candidates=payload.get("candidates", []),
            timestamp_monotonic_s=payload.get("timestamp_monotonic_s"),
            tx_trigger_sample_index=payload.get("tx_trigger_sample_index"),
            tx_trigger_time_s=payload.get("tx_trigger_time_s"),
        )
        cs.status = "REMOTE_DETECTION_RCVD"
        # If we already have local detection for this cycle, compute fused ranging
        if self.pipeline.last_detection and self.pipeline.last_detection.meta.get("onset_time_s") is not None:
            self.compute_fused_ranging(cs)
        else:
            self.ui.set_cycle_status(cs.cycle_id, cs.status)

    def compute_fused_ranging(self, cs) -> None:
        local_det = self.pipeline.last_detection
        remote_det = cs.remote_detection
        if not local_det or not remote_det:
            return
        if cs.status == "FAILED":
            return
        anchor_report = {
            "toa_time_offset_s": local_det.meta.get("onset_time_s"),
            "sample_rate": local_det.meta.get("sample_rate"),
        }
        target_report = {
            "toa_time_offset_s": remote_det.toa_time_offset_s,
            "sample_rate": remote_det.sample_rate,
        }
        result = self.ranging_algo.estimate_from_reports(anchor_report, target_report)
        if result is None:
            return
        self.history.append(result)
        self.ui.add_history_item(result.distance_m, result.quality)
        self.ui.update_distance_display(result.distance_m, result.quality)
        cs.status = "RANGING_DONE"
        self.session_state.prune_old_cycles()
        self.ui.set_cycle_status(cs.cycle_id, cs.status)

    @staticmethod
    def _text_to_device_index(text: str) -> int | None:
        if ":" in text:
            try:
                return int(text.split(":")[0])
            except ValueError:
                return None
        return None

    def _render_waveform_pixmap(self, samples: np.ndarray, sample_rate: int, title: str):
        try:
            import matplotlib
            matplotlib.use("Agg")
            import matplotlib.pyplot as plt  # type: ignore
            from io import BytesIO
            from PySide6.QtGui import QPixmap
        except Exception:
            return None
        if samples is None or len(samples) == 0:
            return None
        fig, ax = plt.subplots(figsize=(3, 1.5))
        n = min(len(samples), sample_rate // 10)  # show first 0.1s
        ax.plot(samples[:n])
        ax.set_title(title)
        ax.set_xticks([])
        ax.set_yticks([])
        fig.tight_layout()
        buf = BytesIO()
        fig.savefig(buf, format="png")
        plt.close(fig)
        buf.seek(0)
        pix = QPixmap()
        pix.loadFromData(buf.read(), "PNG")
        return pix

    def _update_waveform_images(self, tx_samples, tx_sr, rx_samples, rx_sr) -> None:
        if tx_samples is not None and tx_sr is not None:
            pix = self._render_waveform_pixmap(tx_samples, tx_sr, "TX")
            if pix:
                self.ui.update_tx_waveform(pix)
        if rx_samples is not None and rx_sr is not None:
            pix = self._render_waveform_pixmap(rx_samples, rx_sr, "RX")
            if pix:
                self.ui.update_rx_waveform(pix)

    def _qm_to_dict(self, qm):
        if qm is None:
            return {}
        try:
            return asdict(qm)
        except Exception:
            return {}
