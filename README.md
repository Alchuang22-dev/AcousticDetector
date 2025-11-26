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