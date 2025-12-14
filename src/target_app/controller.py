# target_app/controller.py
from __future__ import annotations

from core.config import AudioConfig, ProbeConfig, ScenarioConfig
from core.processing_pipeline import ProcessingPipeline
from core.messaging import MessagingClient
from core.models import RangingResult


class TargetController:
    """
    目标设备业务逻辑控制层。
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

        # 目标设备作为 client
        self.messaging = MessagingClient(is_server=False, port=50001)
        self.ui.set_controller(self)

    def start(self) -> None:
        """
        启动通信等。
        """
        self.messaging.on_message = self.on_message
        self.messaging.start()

    def on_message(self, data: dict) -> None:
        """
        处理来自锚节点的消息。
        """
        # 预留：处理调度/同步消息。此处仅回显测距结果。
        msg_type = data.get("type")
        if msg_type == "ranging_result":
            payload = data.get("payload", {})
            dist = payload.get("distance_m")
            quality = payload.get("quality", 0.0)
            if dist is not None:
                self.ui.update_distance_display(dist, quality)

    def on_new_result(self, result: RangingResult) -> None:
        """
        有新测距结果时更新 UI。
        """
        self.ui.update_distance_display(result.distance_m, result.quality)
