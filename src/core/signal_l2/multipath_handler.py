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
        ...
