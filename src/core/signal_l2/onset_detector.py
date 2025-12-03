# core/signal_l2/onset_detector.py
from __future__ import annotations
from dataclasses import dataclass

from core.models import DetectionResult, DetectionCandidate
from core.config import DetectionConfig


@dataclass
class OnsetEstimate:
    chosen_candidate: DetectionCandidate | None
    estimated_time_s: float | None


class OnsetDetector:
    """
    负责从 DetectionResult 中选出“起始点/ToA”，考虑：
    - 多径（优先选择最早到达的可信路径）
    - 阈值/quality 等。
    """

    def __init__(self, cfg: DetectionConfig):
        self.cfg = cfg

    def estimate_onset(
        self,
        detection_result: DetectionResult,
        sample_rate: int,
    ) -> OnsetEstimate:
        """
        输出估计的 ToA（单位 s），并记录选中的候选。
        """
        if not detection_result.candidates:
            return OnsetEstimate(chosen_candidate=None, estimated_time_s=None)

        if detection_result.chosen_index is not None:
            cand = detection_result.candidates[detection_result.chosen_index]
        else:
            if self.cfg.prefer_first_path:
                cand = min(detection_result.candidates, key=lambda c: c.sample_index)
            else:
                cand = max(detection_result.candidates, key=lambda c: c.metric_value)

        time_s = cand.sample_index / sample_rate
        cand.time_offset_s = time_s
        return OnsetEstimate(chosen_candidate=cand, estimated_time_s=time_s)
