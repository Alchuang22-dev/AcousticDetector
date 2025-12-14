# anchor_app/controller.py
from __future__ import annotations

import csv
from typing import List

from PySide6 import QtCore
import socket

from core.config import AudioConfig, ProbeConfig, ScenarioConfig
from core.processing_pipeline import ProcessingPipeline
from core.messaging import MessagingClient
from core.models import RangingResult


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
        self.pipeline.on_new_result = self.on_new_result

        self.messaging = MessagingClient(is_server=True, port=50001)
        self.ui.set_controller(self)

        self.measure_timer = QtCore.QTimer()
        self.measure_timer.timeout.connect(self.run_single_measurement)
        self.history: List[RangingResult] = []
        self._init_ui()

    def _init_ui(self) -> None:
        algos = ["beepbeep_like", "two_way_tof", "doppler_tracking"]
        self.ui.populate_algorithms(algos)
        self.refresh_audio_devices()
        self.update_local_ips()

    # === Lifecycle === #
    def start(self) -> None:
        self.messaging.on_message = self.on_message
        self.start_messaging("0.0.0.0", self.messaging.port)
        self.update_local_ips()

    def start_messaging(self, host: str, port: int) -> None:
        self.messaging.host = host
        self.messaging.port = port
        self.messaging.start()
        self.ui.set_connection_status("listening")
        self.update_local_ips()

    # === Messaging callbacks === #
    def on_message(self, data: dict) -> None:
        msg_type = data.get("type")
        if msg_type == "ranging_result":
            payload = data.get("payload", {})
            dist = payload.get("distance_m")
            quality = payload.get("quality", 0.0)
            if dist is not None:
                self.ui.update_distance_display(dist, quality)
                self.ui.add_history_item(dist, quality)

    # === Measurement === #
    def run_single_measurement(self) -> None:
        self.apply_ui_settings()
        bw = self.pipeline.beacon_waveform
        if bw:
            self.ui.update_tx_info(
                f"Beacon ID: {bw.beacon_id}\n"
                f"Samples: {len(bw.samples)} | Duration: {bw.duration_s:.3f}s\n"
                f"Sample rate: {bw.sample_rate} | Carrier: {self.pipeline.beacon_cfg.carrier_freq} Hz\n"
                f"Amplitude: {self.pipeline.beacon_cfg.amplitude}"
            )
        result = self.pipeline.run_single_ranging_cycle_anchor()
        if result:
            self.history.append(result)
            self.ui.add_history_item(result.distance_m, result.quality)
            if len(self.history) >= 2:
                disp = self.history[-1].distance_m - self.history[-2].distance_m
                self.ui.update_displacement_display(disp)
            self.messaging.send_ranging_result(result)
        rec = self.pipeline.last_recording
        if rec:
            self.ui.update_rx_info(
                f"Recorded samples: {len(rec.samples)} | Duration: {len(rec.samples)/rec.sample_rate:.3f}s\n"
                f"Sample rate: {rec.sample_rate}\n"
                f"Role: {rec.device_role}"
            )

    def start_measurement_loop(self) -> None:
        hz = max(1, int(self.ui.spin_refresh.value()))
        interval_ms = int(1000 / hz)
        self.measure_timer.start(interval_ms)

    def stop_measurement_loop(self) -> None:
        self.measure_timer.stop()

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

    def on_new_result(self, result: RangingResult) -> None:
        self.ui.update_distance_display(result.distance_m, result.quality)

    # === UI helpers === #
    def refresh_audio_devices(self) -> None:
        try:
            import sounddevice as sd  # type: ignore

            devices = [f"{i}: {d['name']}" for i, d in enumerate(sd.query_devices())]
        except Exception:
            devices = ["Default"]
        self.ui.populate_devices(devices)

    def apply_ui_settings(self) -> None:
        play_idx = self._text_to_device_index(self.ui.combo_play.currentText())
        rec_idx = self._text_to_device_index(self.ui.combo_rec.currentText())
        self.pipeline.audio_cfg.playback_device = play_idx
        self.pipeline.audio_cfg.record_device = rec_idx
        self.pipeline.beacon_cfg.carrier_freq = float(self.ui.spin_carrier.value())
        self.pipeline.beacon_cfg.amplitude = float(self.ui.spin_amplitude.value())
        # TODO: swap ranging_algorithm according to self.ui.combo_algo.currentText()

    def save_history_to_csv(self, path: str) -> None:
        with open(path, "w", newline="", encoding="utf-8") as f:
            writer = csv.writer(f)
            writer.writerow(["timestamp", "distance_m", "quality", "algorithm"])
            for r in self.history:
                writer.writerow([r.timestamp, r.distance_m, r.quality, r.algorithm])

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

    @staticmethod
    def _text_to_device_index(text: str) -> int | None:
        if ":" in text:
            try:
                return int(text.split(":")[0])
            except ValueError:
                return None
        return None
