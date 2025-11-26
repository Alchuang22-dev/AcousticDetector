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