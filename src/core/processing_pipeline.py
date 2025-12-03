# core/processing_pipeline.py
from __future__ import annotations

from typing import Callable, Optional

import numpy as np

from .config import (
    AudioConfig,
    ProbeConfig,
    BeaconConfig,
    DetectionConfig,
    QualityConfig,
    ScenarioConfig,
)
from .audio_io import AudioIO
from .models import (
    BeaconWaveform,
    RawRecording,
    DetectionResult,
    RangingResult,
    MeasurementSession,
)
from .signal_l1.beacon import BeaconDesign
from .signal_l1.modulation import create_modulator
from .signal_l2.matched_filter import MatchedFilter
from .signal_l2.code_detection import CodeDetector, CodeDetectionInput
from .signal_l2.onset_detector import OnsetDetector
from .signal_l2.multipath_handler import MultipathHandler
from .signal_l2.quality_assessment import QualityAssessor
from .ranging_algorithms.beepbeep_like import BeepBeepLikeAlgorithm
from .calibration.hardware_calibration import HardwareCalibrationProfile, HardwareCalibrator
from .calibration.channel_calibration import ChannelCalibrationProfile, ChannelCalibrator


class ProcessingPipeline:
    """
    端到端声波测距流水线（增强版）：

    send path:
      beacon design + modulation → wave playback

    receive path:
      raw recording → (optional: hardware EQ / latency compensation)
                   → matched filter / correlation
                   → code detection (multi-candidate)
                   → onset estimation (ToA)
                   → multipath analysis
                   → ranging algorithm (ToF → distance)
                   → quality assessment
                   → (optional) calibration /环境修正
    """

    def __init__(
        self,
        role: str,
        audio_cfg: AudioConfig | None = None,
        beacon_cfg: BeaconConfig | None = None,
        detection_cfg: DetectionConfig | None = None,
        quality_cfg: QualityConfig | None = None,
        scenario_cfg: ScenarioConfig | None = None,
        probe_cfg: ProbeConfig | None = None,  # fallback /调试用
    ):
        self.role = role  # "anchor" / "target"
        self.audio_cfg = audio_cfg or AudioConfig()
        self.beacon_cfg = beacon_cfg or BeaconConfig()
        self.detection_cfg = detection_cfg or DetectionConfig()
        self.quality_cfg = quality_cfg or QualityConfig()
        self.scenario_cfg = scenario_cfg or ScenarioConfig()
        self.probe_cfg = probe_cfg or ProbeConfig()

        # I/O
        self.audio = AudioIO(self.audio_cfg)

        # Beacon & modulation
        self.beacon_design = BeaconDesign(self.beacon_cfg)
        self.modulator = create_modulator(self.beacon_cfg)
        self.beacon_waveform: BeaconWaveform | None = None

        # Receive-side processing
        self.matched_filter = MatchedFilter()
        self.code_detector = CodeDetector(self.detection_cfg)
        self.onset_detector = OnsetDetector(self.detection_cfg)
        self.multipath_handler = MultipathHandler(self.detection_cfg)
        self.quality_assessor = QualityAssessor(self.quality_cfg)

        # Calibration
        self.hw_calibrator = HardwareCalibrator()
        self.hw_profile: HardwareCalibrationProfile | None = None
        self.channel_calibrator = ChannelCalibrator()
        self.channel_profile: ChannelCalibrationProfile | None = None

        # Ranging algorithm（例如 BeepBeep-like）
        self.ranging_algorithm = BeepBeepLikeAlgorithm()

        # Session
        self.current_session: MeasurementSession | None = None

        # Callback for GUI / upper layer
        self.on_new_result: Optional[Callable[[RangingResult], None]] = None

    # === 初始化 / 会话管理 === #

    def init_beacon(self) -> None:
        """
        初始化 beacon 波形（设计符号序列 + 调制）。
        """
        self.beacon_waveform = self.beacon_design.build_waveform(self.audio_cfg.sample_rate)

    def start_session(self, scenario_name: str) -> None:
        """
        开启新测距会话。
        """
        self.current_session = MeasurementSession(role=self.role, scenario=scenario_name)
        self.audio.open()
        if self.beacon_waveform is None:
            self.init_beacon()

    def stop_session(self) -> None:
        """
        关闭会话，释放资源。
        """
        self.audio.close()

    # === 发射 / 录音基本操作 === #

    def play_beacon(self) -> None:
        """
        播放 beacon 波形（用于一轮测距）。
        """
        if self.beacon_waveform is None:
            self.init_beacon()
        self.audio.play_blocking(self.beacon_waveform.samples)

    def record_once(self, duration_s: float) -> RawRecording:
        """
        简单阻塞式录音，用于 demo。
        """
        rec = self.audio.record_blocking(duration_s)
        if self.current_session:
            self.current_session.recordings.append(rec)
        return rec

    # === 一次完整的“接收端处理 + 测距”步骤 === #

    def process_received_signal(
        self,
        recording: RawRecording,
    ) -> tuple[DetectionResult | None, RangingResult | None]:
        """
        将一次录音转换成 DetectionResult + RangingResult。
        步骤包括：
          - (可选) 硬件 EQ / 延迟补偿
          - 匹配滤波 / 相关
          - code detection（多候选）
          - onset detection（选取 ToA）
          - multipath 分析
          - 调用测距算法（需要 anchor/target 两端的时序信息）
          - 质量评估 / 校准修正
        """
        ...

    # === 高层封装：单次测距（anchor / target 的调用方式稍有不同） === #

    def run_single_ranging_cycle_anchor(self) -> RangingResult | None:
        """
        锚节点视角的单次测距过程。
        具体流程（示意）：
          - 通知 target 准备录音
          - 播放 beacon
          - 锚自己录音（用于自校准）
          - 接收 target 回传的检测/时间信息（通过 messaging）
          - 组合信息调用 ranging_algorithm
        这里只预留接口，具体实现留给上层控制器。
        """
        ...

    def run_single_ranging_cycle_target(self) -> RangingResult | None:
        """
        目标设备视角的单次测距过程。
        """
        ...
