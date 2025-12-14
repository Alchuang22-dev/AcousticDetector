# target_app/controller.py
from __future__ import annotations

from typing import List

from PySide6 import QtCore
import socket

from core.config import AudioConfig, ProbeConfig, ScenarioConfig
from core.processing_pipeline import ProcessingPipeline
from core.messaging import MessagingClient
from core.models import RangingResult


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

    def _init_ui(self) -> None:
        self.refresh_audio_devices()
        self.update_local_ips()

    def start(self) -> None:
        self.messaging.on_message = self.on_message
        self.start_messaging(self.messaging.host, self.messaging.port)

    def start_messaging(self, host: str, port: int) -> None:
        self.messaging.host = host
        self.messaging.port = port
        self.messaging.start()
        self.ui.set_connection_status("connected")
        self.update_local_ips()

    def on_message(self, data: dict) -> None:
        # Hook for future schedule/control messages
        msg_type = data.get("type")
        if msg_type == "ranging_result":
            payload = data.get("payload", {})
            dist = payload.get("distance_m")
            quality = payload.get("quality", 0.0)
            if dist is not None:
                self.ui.update_distance_display(dist, quality)

    def run_single_measurement(self) -> None:
        self.apply_ui_settings()
        bw = self.pipeline.beacon_waveform
        if bw:
            self.ui.update_tx_info(
                f"(Listening) Beacon ID: {bw.beacon_id}\n"
                f"Expect carrier: {self.pipeline.beacon_cfg.carrier_freq} Hz\n"
                f"Samples: {len(bw.samples)} | Duration: {bw.duration_s:.3f}s"
            )
        result = self.pipeline.run_single_ranging_cycle_target()
        if result:
            self.messaging.send_ranging_result(result)
        rec = self.pipeline.last_recording
        if rec:
            self.ui.update_rx_info(
                f"Recorded samples: {len(rec.samples)} | Duration: {len(rec.samples)/rec.sample_rate:.3f}s\n"
                f"Sample rate: {rec.sample_rate}\n"
                f"Role: {rec.device_role}"
            )

    def start_measurement_loop(self) -> None:
        # Use same refresh rate as anchor UI default (20 Hz)
        self.measure_timer.start(50)

    def stop_measurement_loop(self) -> None:
        self.measure_timer.stop()

    def on_new_result(self, result: RangingResult) -> None:
        self.ui.update_distance_display(result.distance_m, result.quality)

    def refresh_audio_devices(self) -> None:
        try:
            import sounddevice as sd  # type: ignore

            devices = [f"{i}: {d['name']}" for i, d in enumerate(sd.query_devices())]
        except Exception:
            devices = ["Default"]
        self.ui.populate_devices(devices)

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
