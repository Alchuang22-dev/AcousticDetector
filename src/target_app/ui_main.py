# target_app/ui_main.py
from __future__ import annotations

from PySide6 import QtWidgets, QtCore


class TargetMainWindow(QtWidgets.QMainWindow):
    """
    Target GUI: device selection, connection, controls, and result display.
    """

    def __init__(self):
        super().__init__()
        self.controller = None
        self._setup_ui()

    def _setup_ui(self) -> None:
        self.setWindowTitle("Target Acoustic Ranging")
        central = QtWidgets.QWidget()
        main_layout = QtWidgets.QVBoxLayout(central)

        # Audio devices
        device_group = QtWidgets.QGroupBox("Audio Devices")
        device_layout = QtWidgets.QFormLayout(device_group)
        self.combo_play = QtWidgets.QComboBox()
        self.combo_rec = QtWidgets.QComboBox()
        self.btn_refresh_devices = QtWidgets.QPushButton("Refresh Devices")
        device_layout.addRow("Playback:", self.combo_play)
        device_layout.addRow("Record:", self.combo_rec)
        device_layout.addRow(self.btn_refresh_devices)

        # Connection controls
        conn_group = QtWidgets.QGroupBox("Connection")
        conn_layout = QtWidgets.QFormLayout(conn_group)
        self.edit_host = QtWidgets.QLineEdit("127.0.0.1")
        self.spin_port = QtWidgets.QSpinBox()
        self.spin_port.setRange(1, 65535)
        self.spin_port.setValue(50001)
        self.btn_connect = QtWidgets.QPushButton("Connect to Anchor")
        self.label_conn = QtWidgets.QLabel("Status: idle")
        self.label_ips = QtWidgets.QLabel("Local IPs: --")
        conn_layout.addRow("Anchor Host:", self.edit_host)
        conn_layout.addRow("Port:", self.spin_port)
        conn_layout.addRow(self.btn_connect)
        conn_layout.addRow(self.label_conn)
        conn_layout.addRow(self.label_ips)

        # Controls
        ctrl_layout = QtWidgets.QHBoxLayout()
        self.btn_start = QtWidgets.QPushButton("Start")
        self.btn_stop = QtWidgets.QPushButton("Stop")
        ctrl_layout.addWidget(self.btn_start)
        ctrl_layout.addWidget(self.btn_stop)

        # Latest result
        result_group = QtWidgets.QGroupBox("Latest Result")
        res_layout = QtWidgets.QFormLayout(result_group)
        self.label_distance = QtWidgets.QLabel("Distance: -- m")
        self.label_quality = QtWidgets.QLabel("Quality: --")
        res_layout.addRow(self.label_distance)
        res_layout.addRow(self.label_quality)

        # Debug signals
        debug_group = QtWidgets.QGroupBox("Debug Signals")
        debug_layout = QtWidgets.QHBoxLayout(debug_group)
        self.text_tx = QtWidgets.QTextEdit()
        self.text_tx.setReadOnly(True)
        self.text_tx.setPlaceholderText("Transmit signal summary / preview")
        self.text_rx = QtWidgets.QTextEdit()
        self.text_rx.setReadOnly(True)
        self.text_rx.setPlaceholderText("Received signal summary / preview")
        wave_layout = QtWidgets.QVBoxLayout()
        self.label_tx_wave = QtWidgets.QLabel()
        self.label_rx_wave = QtWidgets.QLabel()
        self.label_tx_wave.setMinimumHeight(120)
        self.label_rx_wave.setMinimumHeight(120)
        self.label_tx_wave.setStyleSheet("border: 1px solid #ccc;")
        self.label_rx_wave.setStyleSheet("border: 1px solid #ccc;")
        wave_layout.addWidget(QtWidgets.QLabel("TX Waveform"))
        wave_layout.addWidget(self.label_tx_wave)
        wave_layout.addWidget(QtWidgets.QLabel("RX Waveform"))
        wave_layout.addWidget(self.label_rx_wave)
        debug_layout.addWidget(self.text_tx)
        debug_layout.addWidget(self.text_rx)
        debug_layout.addLayout(wave_layout)

        # History
        hist_group = QtWidgets.QGroupBox("History")
        hist_layout = QtWidgets.QVBoxLayout(hist_group)
        self.list_history = QtWidgets.QListWidget()
        hist_layout.addWidget(self.list_history)

        # Assemble
        main_layout.addWidget(device_group)
        main_layout.addWidget(conn_group)
        main_layout.addLayout(ctrl_layout)
        main_layout.addWidget(result_group)
        main_layout.addWidget(debug_group)
        main_layout.addWidget(hist_group)
        main_layout.addStretch()
        self.setCentralWidget(central)

        # Signals
        self.btn_start.clicked.connect(self._on_start_clicked)
        self.btn_stop.clicked.connect(self._on_stop_clicked)
        self.btn_refresh_devices.clicked.connect(self._on_refresh_devices)
        self.btn_connect.clicked.connect(self._on_connect_clicked)

    def set_controller(self, controller) -> None:
        self.controller = controller

    def update_distance_display(self, distance_m: float, quality: float) -> None:
        self.label_distance.setText(f"Distance: {distance_m:.2f} m")
        self.label_quality.setText(f"Quality: {quality:.2f}")
        self.list_history.addItem(f"{self.list_history.count()+1:03d}: {distance_m:.3f} m | q={quality:.2f}")
        self.list_history.scrollToBottom()

    def set_connection_status(self, text: str) -> None:
        self.label_conn.setText(f"Status: {text}")

    def set_local_ips(self, ips: list[str], port: int) -> None:
        if ips:
            self.label_ips.setText("Local IPs: " + ", ".join(f"{ip}:{port}" for ip in ips))
        else:
            self.label_ips.setText("Local IPs: --")

    def populate_devices(self, outputs: list[str], inputs: list[str]) -> None:
        self.combo_play.clear()
        self.combo_rec.clear()
        self.combo_play.addItems(outputs)
        self.combo_rec.addItems(inputs)

    def update_tx_info(self, text: str) -> None:
        self.text_tx.setPlainText(text)

    def update_rx_info(self, text: str) -> None:
        self.text_rx.setPlainText(text)

    def update_tx_waveform(self, pixmap) -> None:
        if pixmap:
            self.label_tx_wave.setPixmap(pixmap.scaled(self.label_tx_wave.size(), QtCore.Qt.KeepAspectRatio, QtCore.Qt.SmoothTransformation))

    def update_rx_waveform(self, pixmap) -> None:
        if pixmap:
            self.label_rx_wave.setPixmap(pixmap.scaled(self.label_rx_wave.size(), QtCore.Qt.KeepAspectRatio, QtCore.Qt.SmoothTransformation))

    # === Slots === #
    def _on_start_clicked(self) -> None:
        if self.controller:
            self.controller.start_measurement_loop()

    def _on_stop_clicked(self) -> None:
        if self.controller:
            self.controller.stop_measurement_loop()

    def _on_refresh_devices(self) -> None:
        if self.controller:
            self.controller.refresh_audio_devices()

    def _on_connect_clicked(self) -> None:
        if self.controller:
            self.controller.start_messaging(self.edit_host.text(), int(self.spin_port.value()))
