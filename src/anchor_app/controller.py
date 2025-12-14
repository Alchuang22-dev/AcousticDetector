# anchor_app/controller.py
from __future__ import annotations

from core.config import AudioConfig, ProbeConfig, ScenarioConfig
from core.processing_pipeline import ProcessingPipeline
from core.messaging import MessagingClient
from core.models import RangingResult


class AnchorController:
    """
    锚节点业务逻辑控制层：
    - 管理 ProcessingPipeline
    - 管理与目标设备的通信
    - 将结果推给 UI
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

    def start(self) -> None:
        """
        启动通信等。
        """
        self.messaging.on_message = self.on_message
        self.messaging.start()

    def on_message(self, data: dict) -> None:
        """
        处理来自目标设备的消息。
        """
        msg_type = data.get("type")
        if msg_type == "ranging_result":
            payload = data.get("payload", {})
            dist = payload.get("distance_m")
            quality = payload.get("quality", 0.0)
            if dist is not None:
                self.ui.update_distance_display(dist, quality)

    def run_single_measurement(self) -> None:
        """
        执行简化的单次测距流程。
        """
        # Anchor 播放并录音本地信号，然后将检测结果发送给目标（此处简化为本地）
        result = self.pipeline.run_single_ranging_cycle_anchor()
        if result:
            self.messaging.send_ranging_result(result)

    def on_new_result(self, result: RangingResult) -> None:
        """
        ProcessingPipeline 回调：有新测距结果。
        """
        self.ui.update_distance_display(result.distance_m, result.quality)
