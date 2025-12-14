# anchor_app/ui_main.py
from __future__ import annotations

from typing import Callable, Optional

from PySide6 import QtWidgets, QtCore


class AnchorMainWindow(QtWidgets.QMainWindow):
    """
    锚节点 GUI：
    - 开始测距按钮
    - 结束测距按钮
    - 显示最近一次测距结果
    """

    def __init__(self):
        super().__init__()
        self.controller = None  # 由外部注入
        self._setup_ui()

    def _setup_ui(self) -> None:
        """
        初始化界面布局。
        """
        self.setWindowTitle("Anchor Acoustic Ranging")
        central = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(central)

        self.btn_start = QtWidgets.QPushButton("开始测距")
        self.btn_stop = QtWidgets.QPushButton("结束测距")
        self.label_distance = QtWidgets.QLabel("距离: -- m")
        self.label_quality = QtWidgets.QLabel("质量: --")

        layout.addWidget(self.btn_start)
        layout.addWidget(self.btn_stop)
        layout.addWidget(self.label_distance)
        layout.addWidget(self.label_quality)
        layout.addStretch()

        self.setCentralWidget(central)

        self.btn_start.clicked.connect(self._on_start_clicked)
        self.btn_stop.clicked.connect(self._on_stop_clicked)

    def set_controller(self, controller) -> None:
        self.controller = controller

    def update_distance_display(self, distance_m: float, quality: float) -> None:
        """
        更新测距结果显示。
        """
        self.label_distance.setText(f"距离: {distance_m:.2f} m")
        self.label_quality.setText(f"质量: {quality:.2f}")

    # === Slots === #
    def _on_start_clicked(self) -> None:
        if self.controller:
            self.controller.run_single_measurement()

    def _on_stop_clicked(self) -> None:
        # 预留：停止持续测距或关闭资源
        pass
