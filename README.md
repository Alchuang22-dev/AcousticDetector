# AcousticDetector
物联网大作业

## 框架结构

```
acoustic_ranging/
├─ requirements.txt
├─ README.md
├─ config/
│  └─ default.yaml
├─ core/
│  ├─ __init__.py
│  ├─ config.py
│  ├─ models.py
│  ├─ audio_io.py
│  ├─ processing_pipeline.py
│  ├─ messaging.py
│  ├─ signal_l1/                 # 发送端 / 低层信号设计（Beacon + 调制）
│  │   ├─ __init__.py
│  │   ├─ beacon.py
│  │   ├─ modulation.py
│  │   └─ channel_model.py       # 可选：仿真 / 校准用
│  ├─ signal_l2/                 # 接收端鲁棒检测 / 解调 / 多径处理
│  │   ├─ __init__.py
│  │   ├─ matched_filter.py
│  │   ├─ code_detection.py
│  │   ├─ onset_detector.py
│  │   ├─ multipath_handler.py
│  │   └─ quality_assessment.py
│  ├─ calibration/               # 硬件 & 声道校准
│  │   ├─ __init__.py
│  │   ├─ hardware_calibration.py
│  │   └─ channel_calibration.py
│  └─ ranging_algorithms/
│       ├─ __init__.py
│       ├─ beepbeep_like.py
│       ├─ twoway_tof.py
│       └─ doppler_tracking.py
├─ anchor_app/
│  ├─ __init__.py
│  ├─ main.py
│  ├─ controller.py
│  └─ ui_main.py
└─ target_app/
   ├─ __init__.py
   ├─ main.py
   ├─ controller.py
   └─ ui_main.py
```

## Recent implementation highlights

- Signal processing: Beacon design supports PN/m-sequence/Gold codes; modulators for BPSK/QPSK/BFSK with demodulation; receive chain includes matched filter, multi-candidate detection, onset, multipath tagging, and quality assessment in `core/processing_pipeline.py`.
- Config & models: `core/config.py` loads YAML into `GlobalConfig`; models cover beacon waveforms, recordings, detection/ranging results, and sessions.
- Audio I/O: `core/audio_io.py` provides blocking playback/record via `sounddevice` with monotonic timestamps.
- Messaging & protocol: JSON-over-socket messaging in `core/messaging.py`; wireless transports with status callbacks in `core/wireless` (TCP/UDP/BLE placeholder) atop `transport_base.py`.
- Ranging algorithms: BeepBeep-like, two-way ToF, and Doppler tracking skeletons filled to keep the pipeline runnable.
- Desktop apps: Anchor/Target PySide6 GUIs with start/stop controls, live distance/quality display, and controllers wiring to the processing pipeline and messaging layer.

## Updated architecture (with protocol/wireless)

```
core/
├─ protocol/ (messages, codec, scheduler, session_state)
└─ wireless/ (transport_base + tcp/udp/ble transports)
anchor_app/ & target_app/ (PySide6 GUI + controllers)
    ↕
core.processing_pipeline (Tx/Rx signal flow)
    ↕
core.signal_l1 / core.signal_l2 / core.ranging_algorithms
```

## Files & interfaces (quick map)

- `core/config.py`: dataclass configs (audio/beacon/detection/quality/scenario); `load_config_from_yaml`.
- `core/models.py`: shared data models (beacon waveform, recording, detection candidates/results, ranging results, session).
- `core/audio_io.py`: blocking playback/record wrappers (sounddevice), returns `RawRecording` with monotonic timestamp.
- `core/processing_pipeline.py`: end-to-end flow; exposed calls `play_beacon`, `record_once`, `process_received_signal`, `run_single_ranging_cycle_anchor/target`.
- `core/messaging.py`: simple JSON-over-TCP messaging; `start`, `send_json`, `send_ranging_result`, `receive_loop`.
- `core/protocol/*`: message shapes (session_id, cycle_id, detection summary, schedule), codec interface, 20 Hz scheduler, session state tracking.
- `core/wireless/*`: transport abstraction `WirelessTransport` (start/stop/connect/send/status) and TCP/UDP/BLE placeholder implementations.
- `core/signal_l1/*`: beacon design (PN/m-seq/Gold), modulators (BPSK/QPSK/BFSK), optional channel model.
- `core/signal_l2/*`: matched filter, candidate detection, onset/ToA estimation, multipath analysis, quality assessment.
- `core/ranging_algorithms/*`: BeepBeep-like, TwoWayToF, Doppler tracking stubs.
- `anchor_app/*` & `target_app/*`: PySide6 GUI + controllers wiring pipeline and messaging.

## Anchor / Target workflow (desktop simplification)

- Anchor（固定端）
  1) 启动应用后，controller 启动 messaging；“开始测距”按钮触发 `pipeline.run_single_ranging_cycle_anchor()`。
  2) Pipeline 生成/播放 Beacon、录音并处理得到 ToA/距离，`on_new_result` 更新 GUI。
  3) 可选：通过 messaging 将测距结果发送给 Target 或上层。

- Target（移动端）
  1) 启动后作为 messaging client 连接 Anchor；可等待调度或手动点击“开始测距”。
  2) 调用 `pipeline.run_single_ranging_cycle_target()` 录音+处理（默认不主动发声），得到本地检测/距离。
  3) 显示本地结果，或将检测/结果回传 Anchor 进行融合（为后续 BeepBeep 双向扩展预留）。

> 后续可替换传输为 BLE/Wi‑Fi、启用 `core/protocol/scheduler.py` 的 20 Hz 调度和乱序/丢包处理，实现高刷新率测距。
