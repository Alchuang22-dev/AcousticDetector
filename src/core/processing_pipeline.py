# core/processing_pipeline.py
from __future__ import annotations

from typing import Callable, Optional

from .config import AudioConfig, ProbeConfig, ScenarioConfig, GlobalConfig
from .audio_io import AudioIO
from .models import ProbeSignal, MeasurementSession, RangingResult, RawRecording
from .ranging_algorithms.beepbeep_like import BeepBeepLikeAlgorithm


class ProcessingPipeline:
    """
    端到端的声波测距流水线：
    - 生成探测信号
    - 播放 / 录音
    - 调用测距算法
    - 回调通知 GUI / 上层逻辑
    """

    def __init__(
        self,
        role: str,
        audio_cfg: AudioConfig | None = None,
        probe_cfg: ProbeConfig | None = None,
        scenario_cfg: ScenarioConfig | None = None,
    ):
        self.role = role  # "anchor" / "target"
        self.audio_cfg = audio_cfg or AudioConfig()
        self.probe_cfg = probe_cfg or ProbeConfig()
        self.scenario_cfg = scenario_cfg or ScenarioConfig()

        self.audio = AudioIO(self.audio_cfg)
        self.probe_anchor: ProbeSignal | None = None
        self.probe_target: ProbeSignal | None = None
        self.algorithm = BeepBeepLikeAlgorithm()
        self.current_session: MeasurementSession | None = None

        self.on_new_result: Optional[Callable[[RangingResult], None]] = None

    def init_probes(self) -> None:
        """
        初始化探测信号（chirp / MLS 等）。
        """
        ...

    def start_session(self, scenario_name: str) -> None:
        """
        开启一次测距会话。
        """
        ...

    def stop_session(self) -> None:
        """
        关闭会话并释放资源。
        """
        ...

    # === 下列方法由 Anchor/Target 上层控制器按流程调用 ===

    def anchor_phase1_emit_and_record(self) -> RawRecording:
        """
        锚节点：发射探测信号并录音。
        """
        ...

    def target_phase1_record(self) -> RawRecording:
        """
        目标设备：在锚节点发声期间录音。
        """
        ...

    def anchor_phase2_record(self) -> RawRecording:
        """
        锚节点：在目标设备发声期间录音。
        """
        ...

    def target_phase2_emit_and_record(self) -> RawRecording:
        """
        目标设备：发射探测信号并录音。
        """
        ...

    def estimate_distance_beepbeep(
        self,
        rec_anchor_phase1: RawRecording,
        rec_target_phase1: RawRecording,
        rec_anchor_phase2: RawRecording,
        rec_target_phase2: RawRecording,
    ) -> RangingResult:
        """
        调用 BeepBeepLike 算法估计距离，并触发 on_new_result。
        """
        ...
