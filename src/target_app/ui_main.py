# target_app/ui_main.py
from __future__ import annotations

from PySide6 import QtWidgets


class TargetMainWindow(QtWidgets.QMainWindow):
    """
    目标设备 GUI：
    - 开始测距按钮
    - 结束测距按钮
    - 显示最近一次测距结果
    """

    def __init__(self):
        super().__init__()
        self.controller = None
        self._setup_ui()

    def _setup_ui(self) -> None:
        """
        初始化界面。
        """
        ...

    def set_controller(self, controller) -> None:
        self.controller = controller

    def update_distance_display(self, distance_m: float, quality: float) -> None:
        """
        更新测距结果显示。
        """
        ...
