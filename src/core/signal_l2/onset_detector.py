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
        ...
