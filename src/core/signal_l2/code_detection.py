# core/signal_l2/code_detection.py
from __future__ import annotations
from dataclasses import dataclass
from typing import List
import numpy as np

from core.models import DetectionCandidate, DetectionResult
from core.config import DetectionConfig
from .matched_filter import MatchedFilterResult


@dataclass
class CodeDetectionInput:
    """
    传给 code detection 的输入，包括相关结果及配置。
    """
    corr_result: MatchedFilterResult
    detection_cfg: DetectionConfig
    beacon_id: int = 0


class CodeDetector:
    """
    基于相关 /匹配滤波的编码检测，
    找到可能的 beacon 出现位置（多径 → 多个候选）。
    """

    def __init__(self, cfg: DetectionConfig):
        self.cfg = cfg

    def detect_candidates(
        self,
        inp: CodeDetectionInput,
    ) -> List[DetectionCandidate]:
        """
        从相关结果中找出若干候选峰（多径）。
        """
        ...

    def build_detection_result(
        self,
        inp: CodeDetectionInput,
        candidates: List[DetectionCandidate],
    ) -> DetectionResult:
        """
        组织成 DetectionResult，留待后续 onset / multipath / quality 分析。
        """
        ...
