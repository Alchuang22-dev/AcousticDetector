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
        if not detection.candidates:
            return QualityMetrics(is_accepted=False)

        metrics = [c.metric_value for c in detection.candidates]
        if not metrics:
            return QualityMetrics(is_accepted=False)

        peak_max = max(metrics)
        peak_second = max(metrics[1:], default=0.0)
        peak_ratio = peak_max / (peak_second + 1e-12)

        snr_db = 10 * (peak_ratio if peak_ratio > 0 else 0)
        is_ok = peak_ratio >= self.cfg.min_peak_ratio
        print(
            f"[Quality] peak_max={peak_max:.6f} second={peak_second:.6f} "
            f"peak_ratio={peak_ratio:.3f} min_ratio={self.cfg.min_peak_ratio} accepted={is_ok}"
        )

        return QualityMetrics(
            snr_db=snr_db,
            peak_ratio=peak_ratio,
            multipath_strength=peak_second / (peak_max + 1e-12),
            is_accepted=is_ok,
        )

    def evaluate_ranging(self, ranging: RangingResult) -> QualityMetrics:
        """
        根据测距结果 + 历史结果（可选）评估质量。
        """
        quality = ranging.quality
        is_ok = quality >= 0.5
        return QualityMetrics(
            snr_db=None,
            peak_ratio=None,
            multipath_strength=None,
            is_accepted=is_ok,
        )
