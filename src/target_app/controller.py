# target_app/controller.py
from __future__ import annotations

from typing import List

from PySide6 import QtCore
import socket
import time
import numpy as np
from dataclasses import asdict

from core.config import AudioConfig, ProbeConfig, ScenarioConfig
from core.processing_pipeline import ProcessingPipeline
from core.messaging import MessagingClient
from core.models import RangingResult
from core.protocol.session_state import SessionState


class TargetController:
    """
    Target-side logic: pipeline, messaging, UI wiring, scheduling.
    """

    def __init__(self, ui):
        self.ui = ui
        self.pipeline = ProcessingPipeline(
            role="target",
            audio_cfg=AudioConfig(),
            probe_cfg=ProbeConfig(),
            scenario_cfg=ScenarioConfig(name="open_space"),
        )
        self.pipeline.on_new_result = self.on_new_result

        self.messaging = MessagingClient(is_server=False, port=50001)
        self.ui.set_controller(self)

        self.measure_timer = QtCore.QTimer()
        self.measure_timer.timeout.connect(self.run_single_measurement)
        self._init_ui()
        self.session_state = SessionState(session_id="target_session", role="target")

    def _init_ui(self) -> None:
        self.refresh_audio_devices()
        self.update_local_ips()

    def start(self) -> None:
        self.messaging.on_message = self._handle_message_threadsafe
        self.messaging.on_disconnect = self.on_disconnect
        # 不自动连接，等待用户点击 Connect；保持 idle 状态
        self.ui.set_connection_status("idle")
        self.session_state.current_cycle_id = 0

    def start_messaging(self, host: str, port: int) -> None:
        self.messaging.host = host
        self.messaging.port = port
        self.messaging.start()
        self.ui.set_connection_status("connected" if self.messaging.is_connected() else "idle")
        print(f"[Target] start_messaging host={host} port={port} connected={self.messaging.is_connected()}")
        self.update_local_ips()
        # If not connected (anchor not up), status remains idle and sends are skipped.

    def on_message(self, data: dict) -> None:
        # Hook for future schedule/control messages
        msg_type = data.get("type")
        if msg_type == "ranging_result":
            payload = data.get("payload", {})
            dist = payload.get("distance_m")
            quality = payload.get("quality", 0.0)
            if dist is not None:
                if quality >= 0.5 and self.messaging.is_connected():
                    self.ui.update_distance_display(dist, quality)
        elif msg_type == "detection_report":
            # Target may ignore for now or future fusion; placeholder
            pass
        elif msg_type == "CYCLE_START":
            self.session_state.current_cycle_id = data.get("cycle_id", self.session_state.current_cycle_id)
        elif msg_type == "EMIT_SCHEDULE":
            emit_after_ms = data.get("emit_after_ms", 10)
            QtCore.QTimer.singleShot(int(emit_after_ms), self.run_single_measurement)

    def _handle_message_threadsafe(self, data: dict) -> None:
        QtCore.QTimer.singleShot(0, lambda d=data: self.on_message(d))

    def on_disconnect(self) -> None:
        self.measure_timer.stop()
        self.ui.set_connection_status("idle")
        self.ui.update_distance_display(float("nan"), float("nan"))

    def run_single_measurement(self) -> None:
        if not self.messaging.is_connected():
            print("[Target] skip measurement: not connected")
            return
        print(
            f"[Target] run_single_measurement cycle={self.session_state.current_cycle_id} "
            f"sr={self.pipeline.audio_cfg.sample_rate} "
            f"play_dev={self.pipeline.audio_cfg.playback_device} rec_dev={self.pipeline.audio_cfg.record_device}"
        )
        self.apply_ui_settings()
        bw = self.pipeline.beacon_waveform
        if bw:
            self.ui.update_tx_info(
                f"(Listening) Beacon ID: {bw.beacon_id}\n"
                f"Expect carrier: {self.pipeline.beacon_cfg.carrier_freq} Hz\n"
                f"Samples: {len(bw.samples)} | Duration: {bw.duration_s:.3f}s"
            )
            self._update_waveform_images(tx_samples=bw.samples, tx_sr=bw.sample_rate, rx_samples=None, rx_sr=None)
        result = self.pipeline.run_single_ranging_cycle_target()
        if result:
            if result.quality >= 0.5:
                self.messaging.send_ranging_result(result)
            else:
                print(f"[Target] low quality result={result.quality}, distance={result.distance_m}")
        else:
            print("[Target] pipeline returned no ranging result")
        self.send_local_detection_report()
        rec = self.pipeline.last_recording
        if rec:
            self.ui.update_rx_info(
                f"Recorded samples: {len(rec.samples)} | Duration: {len(rec.samples)/rec.sample_rate:.3f}s\n"
                f"Sample rate: {rec.sample_rate}\n"
                f"Role: {rec.device_role}"
            )
            self._update_waveform_images(tx_samples=None, tx_sr=None, rx_samples=rec.samples, rx_sr=rec.sample_rate)

    def start_measurement_loop(self) -> None:
        # Use same refresh rate as anchor UI default (20 Hz)
        self.measure_timer.start(50)

    def stop_measurement_loop(self) -> None:
        self.measure_timer.stop()
        self.ui.update_distance_display(float("nan"), float("nan"))
        try:
            self.messaging.stop()
        except Exception:
            pass
        self.ui.set_connection_status("idle")

    def on_new_result(self, result: RangingResult) -> None:
        self.ui.update_distance_display(result.distance_m, result.quality)

    def refresh_audio_devices(self) -> None:
        try:
            import sounddevice as sd  # type: ignore

            devices = sd.query_devices()
            outputs = [f"{i}: {d['name']}" for i, d in enumerate(devices) if d.get("max_output_channels", 0) > 0]
            inputs = [f"{i}: {d['name']}" for i, d in enumerate(devices) if d.get("max_input_channels", 0) > 0]
        except Exception:
            outputs = ["Default"]
            inputs = ["Default"]
        self.ui.populate_devices(outputs, inputs)

    def update_local_ips(self) -> None:
        ips = []
        try:
            for info in socket.getaddrinfo(socket.gethostname(), None):
                addr = info[4][0]
                if "." in addr and not addr.startswith("127."):
                    ips.append(addr)
        except Exception:
            pass
        ips = sorted(set(ips))
        self.ui.set_local_ips(ips, self.messaging.port)

    def apply_ui_settings(self) -> None:
        play_idx = self._text_to_device_index(self.ui.combo_play.currentText())
        rec_idx = self._text_to_device_index(self.ui.combo_rec.currentText())
        self.pipeline.audio_cfg.playback_device = play_idx
        self.pipeline.audio_cfg.record_device = rec_idx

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
            f"[Target] send_local_detection_report cycle={payload['cycle_id']} "
            f"onset_s={payload['toa_time_offset_s']} quality={payload['quality_score']} "
            f"accepted={payload['accepted']} candidates={len(det.candidates)}"
        )
        self.messaging.send_detection_report(payload)

    def _qm_to_dict(self, qm):
        if qm is None:
            return {}
        try:
            return asdict(qm)
        except Exception:
            return {}
