# core/config.py
from __future__ import annotations
from dataclasses import dataclass, field
from typing import Literal


SPEED_OF_SOUND_DEFAULT = 343.0  # m/s, can be adjusted by calibration


@dataclass
class AudioConfig:
    sample_rate: int = 48000
    buffer_size: int = 1024
    channels: int = 1
    playback_device: int | None = None
    record_device: int | None = None


@dataclass
class ProbeConfig:
    """
    仍保留最简单的 chirp 配置，作为 fallback 或仿真用。
    """
    duration_s: float = 0.02
    f_start: float = 18000.0
    f_end: float = 22000.0
    amplitude: float = 0.7
    repeat_interval_s: float = 0.2


@dataclass
class BeaconConfig:
    """
    Beacon（编码信号）配置：包括码型、载频、码长等。
    """
    beacon_id: int = 0
    code_type: Literal["pn", "m_sequence", "gold", "custom"] = "pn"
    code_length: int = 127
    symbol_rate: float = 2000.0            # symbols per second (baseband)
    carrier_freq: float = 19000.0          # Hz
    guard_interval_s: float = 0.005        # 前/后保护间隔（静默）
    header_symbols: int = 16               # 可选：起始同步序列长度
    footer_symbols: int = 8                # 可选：结束序列长度
    modulation: Literal["bpsk", "qpsk", "fsk"] = "bpsk"
    amplitude: float = 0.7
    orthogonal_index: int | None = None    # 可选：多设备正交索引用于频分或码分


@dataclass
class DetectionConfig:
    """
    接收端检测参数（主要由 host 端统一配置，无需端侧调参）。
    """
    use_matched_filter: bool = True
    peak_threshold_ratio: float = 0.5      # 峰值 / 噪声比阈值
    max_candidates: int = 5                # 多径候选峰数目
    prefer_first_path: bool = True         # 是否优先选择最早到达路径
    multipath_suppression: bool = True


@dataclass
class QualityConfig:
    """
    质量评估 & 结果过滤配置。
    """
    min_snr_db: float = 6.0
    min_peak_ratio: float = 2.0           # 主峰 / 次峰 比
    max_jitter_m: float = 0.1             # 连续测距最大允许抖动
    enable_outlier_rejection: bool = True


@dataclass
class ScenarioConfig:
    name: str = "open_space"  # open_space / noisy / obstructed / high_rate
    extra_noise_suppression: bool = False
    max_range_m: float = 10.0


@dataclass
class GlobalConfig:
    audio: AudioConfig = field(default_factory=AudioConfig)
    probe: ProbeConfig = field(default_factory=ProbeConfig)
    beacon: BeaconConfig = field(default_factory=BeaconConfig)
    detection: DetectionConfig = field(default_factory=DetectionConfig)
    quality: QualityConfig = field(default_factory=QualityConfig)
    scenario: ScenarioConfig = field(default_factory=ScenarioConfig)
    speed_of_sound: float = SPEED_OF_SOUND_DEFAULT


def load_config_from_yaml(path: str) -> GlobalConfig:
    """
    load GlobalConfig from YAML file.
    """
    import yaml

    with open(path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f) or {}

    def build(cls, key: str):
        cfg_dict = data.get(key, {})
        return cls(**cfg_dict) if isinstance(cfg_dict, dict) else cls()

    return GlobalConfig(
        audio=build(AudioConfig, "audio"),
        probe=build(ProbeConfig, "probe"),
        beacon=build(BeaconConfig, "beacon"),
        detection=build(DetectionConfig, "detection"),
        quality=build(QualityConfig, "quality"),
        scenario=build(ScenarioConfig, "scenario"),
        speed_of_sound=float(data.get("speed_of_sound", SPEED_OF_SOUND_DEFAULT)),
    )
