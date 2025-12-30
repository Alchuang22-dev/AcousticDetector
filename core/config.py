# core/config.py
from dataclasses import dataclass, field
from pathlib import Path

ROLE_ANCHOR = "anchor"
ROLE_TARGET = "target"

BASE_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = BASE_DIR / "data"
DATA_DIR.mkdir(parents=True, exist_ok=True)


@dataclass
class AudioConfig:
    sample_rate: int = 48000
    round_duration: float = 1.6        # 单次测距录音总时长 (s)
    anchor_emit_offset: float = 0.25   # 锚节点发声位置 (s)
    target_emit_offset: float = 0.95   # 目标节点发声位置 (s)
    chirp_duration: float = 0.10       # 线性调频时长 (s)
    playback_gain: float = 0.80
    input_channels: int = 1
    output_channels: int = 1
    device: int | None = None          # 声卡索引, None 表默认设备


@dataclass
class DetectionWindow:
    start: float
    end: float


@dataclass
class ProcessingConfig:
    # 针对不同角色/模板的期望检测窗口，避免多路径干扰
    anchor_self_window: DetectionWindow = field(
        default_factory=lambda: DetectionWindow(0.25, 0.45)
    )
    anchor_remote_window: DetectionWindow = field(
        default_factory=lambda: DetectionWindow(0.95, 1.20)
    )
    target_remote_window: DetectionWindow = field(
        default_factory=lambda: DetectionWindow(0.25, 0.40)
    )
    target_self_window: DetectionWindow = field(
        default_factory=lambda: DetectionWindow(0.95, 1.15)
    )
    correlation_threshold: float = 8.0   # 归一化互相关 SNR 阈值
    taper_alpha: float = 0.2             # Tukey 窗系数
    anchor_band: tuple = (7500.0, 8500.0)
    target_band: tuple = (5500.0, 6500.0)


@dataclass
class CalibrationConfig:
    sound_speed: float = 343.0          # m/s，可根据温湿度修正
    d_aa: float = 0.0535                # 扬声器-麦克风间距 (锚) m
    d_bb: float = 0.035                 # 扬声器-麦克风间距 (目标) m
    anchor_system_delay: float = 0.0984
    target_system_delay: float = 0.0


@dataclass
class NetworkConfig:
    anchor_listen_port: int = 50000
    target_listen_port: int = 50001
    target_ip: str = "192.168.1.101"    # 目标设备 IP（锚节点配置）
    anchor_ip: str = "192.168.1.100"    # 锚节点 IP（目标节点配置）
    start_guard: float = 0.5            # start_round 后锚节点等待时间
    round_timeout: float = 5.0         # 等待对端结果超时时间


@dataclass
class LoggerConfig:
    csv_path: Path = field(default_factory=lambda: DATA_DIR / "measurements.csv")
    save_wave: bool = True
    wave_dir: Path = field(default_factory=lambda: DATA_DIR / "waveforms")


audio = AudioConfig()
processing = ProcessingConfig()
calibration = CalibrationConfig()
network = NetworkConfig()
logging = LoggerConfig()