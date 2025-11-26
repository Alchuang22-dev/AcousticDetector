# core/config.py
from dataclasses import dataclass


SPEED_OF_SOUND_DEFAULT = 343.0  # m/s, can be adjusted later


@dataclass
class AudioConfig:
    sample_rate: int = 48000
    buffer_size: int = 1024
    channels: int = 1
    playback_device: int | None = None
    record_device: int | None = None


@dataclass
class ProbeConfig:
    duration_s: float = 0.02
    f_start: float = 18000.0
    f_end: float = 22000.0
    amplitude: float = 0.7
    repeat_interval_s: float = 0.2


@dataclass
class ScenarioConfig:
    name: str = "open_space"  # open_space / noisy / obstructed / high_rate
    extra_noise_suppression: bool = False
    max_range_m: float = 10.0


@dataclass
class GlobalConfig:
    audio: AudioConfig = AudioConfig()
    probe: ProbeConfig = ProbeConfig()
    scenario: ScenarioConfig = ScenarioConfig()
    speed_of_sound: float = SPEED_OF_SOUND_DEFAULT


def load_config_from_yaml(path: str) -> GlobalConfig:
    """
    TODO: load GlobalConfig from YAML file.
    """
    
