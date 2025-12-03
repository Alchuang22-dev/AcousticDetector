# core/signal_l2/multipath_handler.py
from __future__ import annotations
from dataclasses import dataclass
from typing import List

from core.models import DetectionCandidate, DetectionResult
from core.config import DetectionConfig


@dataclass
class MultipathAnalysisResult:
    direct_path: DetectionCandidate | None
    reflected_paths: List[DetectionCandidate]


class MultipathHandler:
    """
    多径 /混响处理模块：
    - 分析候选峰之间的关系
    - 尝试标记 direct path / reflected paths
    - 可用于后续校正或质量评估
    """

    def __init__(self, cfg: DetectionConfig):
        self.cfg = cfg

    def analyze(
        self,
        detection_result: DetectionResult,
    ) -> MultipathAnalysisResult:
        if not detection_result.candidates:
            return MultipathAnalysisResult(direct_path=None, reflected_paths=[])

        # 优先按 sample_index 最早者作为直达，剩余视为反射
        direct = min(detection_result.candidates, key=lambda c: c.sample_index)
        reflected = [c for c in detection_result.candidates if c is not direct]
        direct.is_direct_path = True
        for c in reflected:
            c.is_direct_path = False

        return MultipathAnalysisResult(direct_path=direct, reflected_paths=reflected)
