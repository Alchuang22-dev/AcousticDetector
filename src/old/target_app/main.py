# target_app/main.py
from __future__ import annotations
import sys

from PySide6 import QtWidgets

from .ui_main import TargetMainWindow
from .controller import TargetController


def main() -> None:
    app = QtWidgets.QApplication(sys.argv)
    window = TargetMainWindow()
    controller = TargetController(window)
    controller.start()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
