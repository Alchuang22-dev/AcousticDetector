# Simple standalone beep emission test for the anchor side.
# Runs independently of messaging/pipeline to verify audio output.

from __future__ import annotations

import argparse

from core.audio_io import AudioIO
from core.config import AudioConfig, BeaconConfig
from core.signal_l1.beacon import BeaconDesign
from core.signal_l1.modulation import create_modulator


def build_beacon_samples(beacon_cfg: BeaconConfig, audio_cfg: AudioConfig):
    """Build the beacon waveform once."""
    design = BeaconDesign(beacon_cfg)
    mod = create_modulator(beacon_cfg)
    beacon = design.build_waveform(audio_cfg.sample_rate)
    if beacon is None:
        raise RuntimeError("Failed to build beacon waveform")
    # Apply modulation (already done inside build_waveform, but keep explicit for clarity)
    samples = mod.apply(beacon.samples, audio_cfg.sample_rate)
    return samples


def main():
    parser = argparse.ArgumentParser(description="Anchor beep output test (no networking).")
    parser.add_argument("--playback-device", type=int, default=None, help="sounddevice playback index; leave empty for default")
    parser.add_argument("--carrier", type=float, default=1900.0, help="carrier frequency in Hz (make it audible for testing)")
    parser.add_argument("--amplitude", type=float, default=0.7, help="beacon amplitude (0.0-1.0)")
    args = parser.parse_args()

    audio_cfg = AudioConfig(playback_device=args.playback_device)
    beacon_cfg = BeaconConfig(carrier_freq=args.carrier, amplitude=args.amplitude)

    # Build samples
    samples = build_beacon_samples(beacon_cfg, audio_cfg)
    peak = float((samples.max() if samples.size else 0.0))
    rms = float((samples**2).mean() ** 0.5) if samples.size else 0.0
    print(
        f"[BeepTest] Built beacon len={len(samples)} dur={len(samples)/audio_cfg.sample_rate:.3f}s "
        f"carrier={beacon_cfg.carrier_freq}Hz amp={beacon_cfg.amplitude} peak={peak:.3f} rms={rms:.3f}"
    )

    # Play once
    audio = AudioIO(audio_cfg)
    audio.open()
    print(f"[BeepTest] Playing on device {audio_cfg.playback_device} (None means default).")
    audio.play_blocking(samples)
    audio.close()
    print("[BeepTest] Done.")


if __name__ == "__main__":
    main()
