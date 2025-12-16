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
        corr_abs = np.abs(inp.corr_result.correlation)
        if corr_abs.size == 0:
            return []

        peak_max = corr_abs.max()
        thresh = self.cfg.peak_threshold_ratio * peak_max

        # 找出大于阈值的索引，并取前 max_candidates 个
        candidate_indices = np.where(corr_abs >= thresh)[0]
        # 按幅值排序
        candidate_indices = candidate_indices[np.argsort(corr_abs[candidate_indices])[::-1]]
        candidate_indices = candidate_indices[: self.cfg.max_candidates]

        # 只保留非负滞后（录音起点之后）的候选
        lags = inp.corr_result.lag_samples[candidate_indices]
        non_negative_mask = lags >= 0
        candidate_indices = candidate_indices[non_negative_mask]
        if candidate_indices.size == 0:
            return []

        candidates: List[DetectionCandidate] = []
        for idx in candidate_indices:
            lag = int(inp.corr_result.lag_samples[idx])
            candidates.append(
                DetectionCandidate(
                    sample_index=lag,
                    time_offset_s=0.0,  # 具体换算由上层传入 sample_rate 后完成
                    metric_value=float(corr_abs[idx]),
                    is_direct_path=False,
                )
            )
        return candidates

    def build_detection_result(
        self,
        inp: CodeDetectionInput,
        candidates: List[DetectionCandidate],
    ) -> DetectionResult:
        """
        组织成 DetectionResult，留待后续 onset / multipath / quality 分析。
        """
        # 根据 prefer_first_path 简单标记 direct path
        if not candidates:
            chosen_idx = None
        else:
            if self.cfg.prefer_first_path:
                chosen_idx = int(np.argmin([c.sample_index for c in candidates]))
            else:
                chosen_idx = int(np.argmax([c.metric_value for c in candidates]))
            candidates[chosen_idx].is_direct_path = True

        return DetectionResult(
            beacon_id=inp.beacon_id,
            candidates=candidates,
            chosen_index=chosen_idx,
            quality_score=0.0,
            meta={"peak_max": float(np.abs(inp.corr_result.correlation).max() if inp.corr_result.correlation.size else 0.0)},
        )
