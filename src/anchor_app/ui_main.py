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
        ...

    def set_controller(self, controller) -> None:
        self.controller = controller

    def update_distance_display(self, distance_m: float, quality: float) -> None:
        """
        更新测距结果显示。
        """
        ...
