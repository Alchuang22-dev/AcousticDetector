# AcousticDetector

**基于声波的双端协作式高刷新率测距系统（BeepBeep 风格）**

本项目是一个面向物联网设备的 **声波测距 / 位移感知系统原型**，目标是在**普通麦克风 + 扬声器**条件下，实现类似 AirTag 的高精度、可扩展测距能力。
系统采用 **声波 + 无线（Wi-Fi / 蓝牙）协作** 的 BeepBeep 思路，支持 **20 Hz 级高刷新率测距**，并针对真实物理环境（噪声、多径、失真）设计了完整的信号结构与接收链路。

---

## 1. 设计目标与特点

### 核心目标

* 在**无需设备时钟同步**的前提下，实现稳定的双端声波测距
* 支持 **20 Hz（50 ms/cycle）** 的连续测距与位移估计
* 可运行于 **PC → IoT / 手机 → 嵌入式设备** 的统一架构

### 关键特点

* **Beacon 化声波信号**：编码 + 调制 + 起止结构，避免仅靠滤波
* **完整接收链路**：匹配滤波 → 码检测 → ToA 起始点估计 → 多径分析
* **双端协作（BeepBeep-like）**：声波传播 + 无线交换检测结果
* **质量评估与容错**：对每次测距给出可信度，支持失败重试
* **模块化架构**：信号设计 / 检测 / 测距算法 / 无线协议解耦

---

## 2. 系统整体架构

```
Anchor App (GUI)                Target App (GUI)
 ┌──────────────┐               ┌──────────────┐
 │  PySide6 UI  │               │  PySide6 UI  │
 │  Controller  │◀── Wireless ─▶│  Controller  │
 └──────┬───────┘               └──────┬───────┘
        │                                │
        ▼                                ▼
   core.processing_pipeline  (Tx / Rx 协调层)
        │
        ├─ signal_l1  Beacon / 编码 / 调制
        ├─ signal_l2  解调 / 检波 / ToA / 多径
        ├─ ranging_algorithms  (BeepBeep / ToF)
        └─ protocol + wireless (20 Hz 调度 & 数据交换)
```

---

## 3. 项目结构

```
acoustic_ranging/
├─ requirements.txt
├─ README.md
├─ config/
│  └─ default.yaml
├─ core/
│  ├─ config.py                # Audio / Beacon / Detection / Quality 配置
│  ├─ models.py                # Beacon / Detection / Ranging 数据模型
│  ├─ audio_io.py              # 声卡播放与录音封装
│  ├─ processing_pipeline.py   # 端到端声波测距流水线
│  ├─ messaging.py             # 简化 JSON-over-socket 通信
│  ├─ protocol/                # BeepBeep 调度 / cycle / message 定义
│  ├─ wireless/                # TCP / UDP / BLE 传输抽象
│  ├─ signal_l1/               # Beacon 设计、调制（BPSK/QPSK/FSK）
│  ├─ signal_l2/               # 匹配滤波、码检测、ToA、多径、质量评估
│  ├─ calibration/             # 硬件 / 环境校准
│  └─ ranging_algorithms/      # BeepBeep-like / TwoWayToF / Doppler
├─ anchor_app/
│  ├─ main.py
│  ├─ controller.py
│  └─ ui_main.py               # Anchor GUI
└─ target_app/
   ├─ main.py
   ├─ controller.py
   └─ ui_main.py
```

---

## 4. Anchor GUI（已实现）

Anchor 端 GUI 已实现完整交互界面，用于**设备管理、参数配置、连接控制与结果可视化**。

### 主要功能区

#### 4.1 音频设备

* 播放设备选择
* 录音设备选择
* 动态刷新设备列表

#### 4.2 测距算法与参数

* 算法选择（BeepBeep / TwoWayToF / 扩展算法）
* 测距刷新率（Hz，默认 20）
* Beacon 载频（Hz）
* 发声幅度（Amplitude）

#### 4.3 无线连接

* Host / Port 配置
* 启动 TCP Server
* 实时连接状态
* 本机可访问 IP 列表（便于局域网连接）

#### 4.4 控制按钮

* **Start**：启动连续测距循环
* **Stop**：停止测距
* **Health Check**：链路/设备状态检查

#### 4.5 实时结果

* 当前距离（m）
* 测距质量评分
* 位移估计（相邻测距差）

#### 4.6 调试与历史

* 发射信号摘要（TX）
* 接收信号摘要（RX）
* 测距历史列表
* CSV 导出
* 历史清空

---

## 5. BeepBeep 风格双端协作（当前实现状态）

### 设计原则

* **声波**：只用于传播距离相关信息
* **无线**：用于交换检测后的 ToA / 时间索引 / 质量信息
* 避免传输原始音频，确保 20 Hz 下可扩展

### 当前状态

* 已具备：

  * Beacon 生成、发射与本地检测
  * 无线消息框架（JSON / TCP）
  * cycle / session / detection 报告数据结构

* 测试中：

  * 双端 detection report 交换
  * Anchor 端集中求解 BeepBeep 距离
  * 20 Hz 调度与乱序处理（`core/protocol`）

---

## 6. 运行方式（PC Demo）

```bash
pip install -r requirements.txt
```

### 启动 Anchor

```bash
python -m anchor_app.main
```

### 启动 Target（另一台机器或同机不同进程）

```bash
python -m target_app.main
```

1. Anchor 启动 Server
2. Target 连接 Anchor
3. 在 Anchor 点击 **Start**，开始连续测距

---

## 7. 适用场景与测试计划

* 空旷环境连续测距
* 噪声环境鲁棒性测试
* 多径 / 遮挡环境
* 高刷新率（20 Hz）位移跟踪
* 多算法对比（BeepBeep vs TwoWayToF）

---

## 8. 后续工作方向

* 完整启用 `protocol/scheduler.py` 的 20 Hz 流水线调度
* BLE / Wi-Fi Direct 传输替换 TCP
* 多 Anchor / 多 Target 支持（CDMA / TDM Beacon）
* 与嵌入式设备（ESP32 / Android）对接
* 更精细的多径建模与自适应质量门限

---

## 9. 说明

本项目是一个**研究与工程导向的教学/实验系统**，重点在于：

* 真实物理环境下声波测距的可行性
* 工程级信号结构与系统架构设计
* 为后续端侧 IoT 实现打基础
