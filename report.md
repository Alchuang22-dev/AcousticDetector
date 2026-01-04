# FINAL REPORT

## Techniques

本作业实现了一套基于双向测距（Two-Way Ranging, TWR）原理的声波测距系统，采用 Python 语言编写，包含 Anchor（锚节点）和 Target（目标节点）两个角色。系统采用了频分复用（FDM）策略来区分不同节点的信号，利用 `core/signal_design.py` 中的 `SignalBank` 类生成线性调频信号（LFM Chirp）。Anchor 节点的发射频段配置为 1500Hz 至 3500Hz，而 Target 节点的发射频段为 4500Hz 至 6500Hz，这种设计有效避免了同频干扰。在信号生成过程中，代码使用了 `scipy.signal.chirp` 生成基础波形，并叠加了 Hanning 窗函数以平滑信号边缘，减少频谱泄露。为了适应不同硬件环境，音频采样率统一设定为 48kHz，单次测量周期的录音时长设定为 1.6 秒。

### **音频收发与双向测距协议**
系统的核心测距流程依赖于精确的音频收发时序控制。在 `core/audio_io.py` 中，封装了 `AudioFrontEnd` 类，利用 `sounddevice.playrec` 实现了全双工的音频流处理，即在播放自身 Chirp 信号的同时同步录制环境声音。这种机制使得节点能够同时捕获“自身发射的直达声（Self）”和“对端发送的信号（Remote）”。测距协议由 Anchor 发起，通过 UDP 网络发送 `round_start` 指令。Target 收到指令后，在预设的延时后启动录音和播放。由于是非同步时钟系统，系统并不依赖绝对时间，而是通过计算相对时间差来消除时钟偏差。具体而言，Anchor 和 Target 分别计算各自接收到对端信号时刻与接收到自身信号时刻的时间差，即 $\Delta_{anchor}$ 和 $\Delta_{target}$。

### **信号处理与高精度检测算法**
接收到的原始音频数据首先经过 `core/processing.py` 中的预处理流水线。系统使用 `scipy.signal.butter` 设计了一个 4 阶巴特沃斯带通滤波器（1000Hz - 8000Hz），滤除低频环境噪声和高频干扰。核心的信号检测算法采用了归一化互相关（Normalized Cross-Correlation, NCC）。为了提高计算效率并降低误判率，代码中引入了“检测窗口（Detection Window）”机制，根据配置预先截取可能出现信号的时间段进行相关性计算。NCC 的计算不仅考虑了信号的形状匹配，还利用局部能量进行归一化，公式如下：
$$ NCC[k] = \frac{\sum (x[n] \cdot t[n-k])}{\sqrt{\sum x[n]^2 \cdot \sum t[n-k]^2}} $$
为了突破采样率带来的精度限制（48kHz 对应约 7mm 的空间分辨率），系统在找到 NCC 峰值后，利用峰值及其左右相邻点进行了抛物线插值（Parabolic Interpolation），从而获取亚采样级（Sub-sample）的精确时刻。代码片段如下所示：
```python
# 抛物线插值核心逻辑
if 0 < peak_idx < len(abs_ncc) - 1:
    y0 = abs_ncc[peak_idx - 1]
    y1 = abs_ncc[peak_idx]
    y2 = abs_ncc[peak_idx + 1]
    denom = 2 * (y0 - 2 * y1 + y2)
    if abs(denom) > 1e-9:
        delta = (y0 - y2) / denom
        refined_idx = peak_idx + delta
```

### **距离解算与数据平滑**
在获取了双方的 $\Delta$ 值后，Anchor 节点通过网络接收 Target 的测量结果，并结合自身的测量数据进行距离解算。距离计算公式消除了处理延时和时钟漂移的影响：
$$ Distance = \frac{c \cdot (\Delta_{anchor} - \Delta_{target})}{2} + Offset $$
其中 $c$ 为声速（默认 343m/s），Offset 为硬件校准参数，包含设备扬声器与麦克风之间的物理间距（$d_{aa}, d_{bb}$）。为了应对声学环境中的多径效应和突发噪声导致的数据抖动，`core/measurement.py` 中集成了一个线性卡尔曼滤波器（Kalman Filter）。该滤波器维护状态估计 $x$ 和协方差矩阵 $P$，通过“预测-更新”循环对原始测距结果进行平滑处理，显著提升了输出距离的稳定性。

### **系统集成与交互实现**
整个系统通过 Python 的 `tkinter` 库构建了图形用户界面（GUI），分别在 `anchor_app.py` 和 `target_app.py` 中实现。GUI 实时显示当前的波形图、测距状态、FPS 以及计算出的距离值。网络通信部分封装在 `UDPJsonEndpoint` 类中，使用独立线程处理 UDP 数据包的收发，确保了界面交互的流畅性。此外，系统还集成了 `MeasurementLogger`，能够将每一轮的原始波形（.wav）和详细测量数据（.csv）自动保存到本地，便于后续的实验分析和算法调优。

## Experiments

### Experiment 1 -- L = 0.5m
实验场地：
![](pics/0.5_basho.jpg)
实验结果：
![](pics/raw_distance_0.5.png)
![](pics/filtered_distance_0.5.png)
fps大致稳定在 0.8 左右