# 代码结构

```
acoustic_ranging/
├── common/                  # [公共库]
│   ├── config.py            # 全局物理参数 (声速, 采样率, 频率范围)
│   ├── logger.py            # 统一日志模块
│   ├── dsp_utils.py         # 信号处理工厂 (Chirp生成, 正交信号, 互相关)
│   ├── acoustic_io.py       # [核心] AudioEngine, 环形缓冲, 异步流
│   └── net_transport.py     # JSON over TCP 通信封装
│
├── anchor/                  # [锚节点 - PC端]
│   ├── main.py              # Flask Web Server 入口
│   ├── logic_controller.py  # 业务逻辑: 状态机, 距离计算, 调度策略
│   └── templates/
│       └── index.html       # 前端: 仪表盘, 参数配置, 波形监控 (无Vue依赖)
│
└── target/                  # [移动节点 - 手机/IoT端]
    ├── main.py              # Flask Web Server 入口
    ├── logic_controller.py  # 业务逻辑: 监听指令, 延时响应, 正交发射
    └── templates/
        └── index.html       # 前端: 连接配置, 信号监控
```

# 运行方式

```
pip install -r requirements.txt
cd source
python -m anchor.main
python -m target.main
```
如果出现报错，请检查您的设备通道数/采样率是否和`acoutsic_io.py`中的数一致。如果不一致，修改该文件。