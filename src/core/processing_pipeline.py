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
    SPEED_OF_SOUND_DEFAULT,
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
        self.speed_of_sound = SPEED_OF_SOUND_DEFAULT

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
        self.last_recording: RawRecording | None = None
        self.last_detection: DetectionResult | None = None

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
        self.last_recording = rec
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
        detection_result: DetectionResult | None = None

        if self.beacon_waveform is None:
            self.init_beacon()
        if self.beacon_waveform is None:
            return None, None

        rec_peak = float(np.max(np.abs(recording.samples))) if len(recording.samples) else 0.0
        rec_rms = float(np.sqrt(np.mean(np.square(recording.samples)))) if len(recording.samples) else 0.0
        print(
            f"[Pipeline] processing start role={self.role} sr={recording.sample_rate} "
            f"len={len(recording.samples)} peak={rec_peak:.6f} rms={rec_rms:.6f}"
        )

        # 1) matched filter / correlation
        template = self.matched_filter.build_template(self.beacon_waveform)
        corr_result = self.matched_filter.apply(recording.samples, template)
        corr_peak = corr_result.correlation.max() if corr_result.correlation.size else 0.0
        print(
            f"[Pipeline] matched_filter done tpl_len={len(template)} corr_len={len(corr_result.correlation)} "
            f"corr_peak={corr_peak:.6f}"
        )

        # 2) code detection（多候选）
        det_input = CodeDetectionInput(
            corr_result=corr_result,
            detection_cfg=self.detection_cfg,
            beacon_id=self.beacon_cfg.beacon_id,
        )
        candidates = self.code_detector.detect_candidates(det_input)
        detection_result = self.code_detector.build_detection_result(det_input, candidates)
        peak_max = det_input.corr_result.correlation.max() if det_input.corr_result.correlation.size else 0.0
        top_vals = [f"{c.metric_value:.6f}" for c in candidates[:3]]
        print(
            f"[Pipeline] candidates={len(candidates)} peak_max={peak_max} sr={recording.sample_rate} "
            f"dur={len(recording.samples)/recording.sample_rate:.3f}s top3={top_vals}"
        )

        # 3) multipath 及 onset
        mp = self.multipath_handler.analyze(detection_result)
        detection_result.meta["multipath"] = {
            "direct_path": mp.direct_path,
            "reflected_count": len(mp.reflected_paths),
        }
        onset = self.onset_detector.estimate_onset(detection_result, recording.sample_rate)
        detection_result.meta["onset_time_s"] = onset.estimated_time_s
        detection_result.meta["sample_rate"] = recording.sample_rate
        print(
            "[Pipeline] onset_estimate "
            f"onset_s={onset.estimated_time_s} chosen_idx={onset.chosen_candidate} "
            f"multipath={detection_result.meta['multipath']}"
        )

        # 4) 质量评估
        quality_metrics = self.quality_assessor.evaluate_detection(detection_result)
        detection_result.quality_score = float(quality_metrics.peak_ratio or 0.0)
        detection_result.meta["quality_metrics"] = quality_metrics
        snr_db = quality_metrics.snr_db if quality_metrics.snr_db is not None else float("nan")
        print(
            "[Pipeline] quality "
            f"snr_db={snr_db:.2f} "
            f"peak_ratio={quality_metrics.peak_ratio} "
            f"multipath_strength={quality_metrics.multipath_strength} "
            f"is_accepted={quality_metrics.is_accepted}"
        )

        # 5) 简单 ToF 距离估计（单向）
        ranging_result: RangingResult | None = None
        if onset.estimated_time_s is not None and quality_metrics.is_accepted:
            distance_m = onset.estimated_time_s * self.speed_of_sound
            ranging_result = RangingResult(
                distance_m=distance_m,
                algorithm=self.ranging_algorithm.name,
                quality=1.0,
                extra={
                    "chosen_candidate": onset.chosen_candidate,
                    "quality_metrics": quality_metrics,
                    "multipath": detection_result.meta["multipath"],
                },
            )
            if self.current_session:
                self.current_session.results.append(ranging_result)
            if self.on_new_result:
                self.on_new_result(ranging_result)
        else:
            print(
                f"[Pipeline] skip ranging: onset={onset.estimated_time_s} accepted={quality_metrics.is_accepted} "
                f"quality={quality_metrics} candidates={len(detection_result.candidates)}"
            )

        self.last_detection = detection_result
        return detection_result, ranging_result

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
        if self.current_session is None:
            self.start_session(self.scenario_cfg.name)
        if self.beacon_waveform is None:
            self.init_beacon()
        play_duration = self.beacon_waveform.duration_s if self.beacon_waveform else 0.2
        self.play_beacon()
        recording = self.record_once(play_duration + 0.05)
        _, ranging = self.process_received_signal(recording)
        return ranging

    def run_single_ranging_cycle_target(self) -> RangingResult | None:
        """
        目标设备视角的单次测距过程。
        """
        if self.current_session is None:
            self.start_session(self.scenario_cfg.name)
        if self.beacon_waveform is None:
            self.init_beacon()

        record_duration = self.beacon_waveform.duration_s if self.beacon_waveform else 0.2
        recording = self.record_once(record_duration + 0.05)
        _, ranging = self.process_received_signal(recording)
        return ranging
