# anchor_app/main.py
from __future__ import annotations
import sys

from PySide6 import QtWidgets

from .ui_main import AnchorMainWindow
from .controller import AnchorController


def main() -> None:
    app = QtWidgets.QApplication(sys.argv)
    window = AnchorMainWindow()
    controller = AnchorController(window)
    controller.start()
    window.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
