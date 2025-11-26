# core/signal_l2/quality_assessment.py
from __future__ import annotations
from dataclasses import dataclass

from core.models import DetectionResult, RangingResult
from core.config import QualityConfig


@dataclass
class QualityMetrics:
    snr_db: float | None = None
    peak_ratio: float | None = None
    multipath_strength: float | None = None
    is_accepted: bool = False


class QualityAssessor:
    """
    质量评估模块：
    - 根据 SNR / peak ratio / multipath 等给出质量得分
    - 决定本次测距是否可接受
    """

    def __init__(self, cfg: QualityConfig):
        self.cfg = cfg

    def evaluate_detection(self, detection: DetectionResult) -> QualityMetrics:
        """
        根据检测阶段的结果评估质量。
        """
        ...

    def evaluate_ranging(self, ranging: RangingResult) -> QualityMetrics:
        """
        根据测距结果 + 历史结果（可选）评估质量。
        """
        ...
