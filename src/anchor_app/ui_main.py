# anchor_app/ui_main.py
from __future__ import annotations

from PySide6 import QtWidgets, QtCore


class AnchorMainWindow(QtWidgets.QMainWindow):
    """
    Anchor GUI: device/algorithm selection, controls, connection, and result display.
    """

    def __init__(self):
        super().__init__()
        self.controller = None  # injected
        self._setup_ui()

    def _setup_ui(self) -> None:
        self.setWindowTitle("Anchor Acoustic Ranging")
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

        # Algorithm & settings
        algo_group = QtWidgets.QGroupBox("Ranging & Settings")
        algo_layout = QtWidgets.QFormLayout(algo_group)
        self.combo_algo = QtWidgets.QComboBox()
        self.spin_refresh = QtWidgets.QSpinBox()
        self.spin_refresh.setRange(5, 100)
        self.spin_refresh.setValue(20)
        self.spin_carrier = QtWidgets.QDoubleSpinBox()
        self.spin_carrier.setRange(1000, 24000)
        self.spin_carrier.setValue(19000)
        self.spin_amplitude = QtWidgets.QDoubleSpinBox()
        self.spin_amplitude.setRange(0.05, 1.0)
        self.spin_amplitude.setSingleStep(0.05)
        self.spin_amplitude.setValue(0.7)
        algo_layout.addRow("Algorithm:", self.combo_algo)
        algo_layout.addRow("Refresh Hz:", self.spin_refresh)
        algo_layout.addRow("Carrier (Hz):", self.spin_carrier)
        algo_layout.addRow("Amplitude:", self.spin_amplitude)

        # Connection controls
        conn_group = QtWidgets.QGroupBox("Connection")
        conn_layout = QtWidgets.QFormLayout(conn_group)
        self.edit_host = QtWidgets.QLineEdit("127.0.0.1")
        self.spin_port = QtWidgets.QSpinBox()
        self.spin_port.setRange(1, 65535)
        self.spin_port.setValue(50001)
        self.btn_connect = QtWidgets.QPushButton("Start Server")
        self.label_conn = QtWidgets.QLabel("Status: idle")
        self.label_ips = QtWidgets.QLabel("Local IPs: --")
        self.label_cycle = QtWidgets.QLabel("Cycle: 0 | state: INIT")
        conn_layout.addRow("Host:", self.edit_host)
        conn_layout.addRow("Port:", self.spin_port)
        conn_layout.addRow(self.btn_connect)
        conn_layout.addRow(self.label_conn)
        conn_layout.addRow(self.label_ips)
        conn_layout.addRow(self.label_cycle)

        # Control buttons
        ctrl_layout = QtWidgets.QHBoxLayout()
        self.btn_start = QtWidgets.QPushButton("Start")
        self.btn_stop = QtWidgets.QPushButton("Stop")
        self.btn_health = QtWidgets.QPushButton("Health Check")
        self.btn_play_test = QtWidgets.QPushButton("Play Test Beacon")
        ctrl_layout.addWidget(self.btn_start)
        ctrl_layout.addWidget(self.btn_stop)
        ctrl_layout.addWidget(self.btn_health)
        ctrl_layout.addWidget(self.btn_play_test)

        # Latest result
        result_group = QtWidgets.QGroupBox("Latest Result")
        res_layout = QtWidgets.QFormLayout(result_group)
        self.label_distance = QtWidgets.QLabel("Distance: -- m")
        self.label_quality = QtWidgets.QLabel("Quality: --")
        self.label_displacement = QtWidgets.QLabel("Displacement: -- m")
        res_layout.addRow(self.label_distance)
        res_layout.addRow(self.label_quality)
        res_layout.addRow(self.label_displacement)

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
        export_layout = QtWidgets.QHBoxLayout()
        self.btn_save_csv = QtWidgets.QPushButton("Save CSV")
        self.btn_clear_hist = QtWidgets.QPushButton("Clear")
        export_layout.addWidget(self.btn_save_csv)
        export_layout.addWidget(self.btn_clear_hist)
        hist_layout.addWidget(self.list_history)
        hist_layout.addLayout(export_layout)

        # Assemble
        main_layout.addWidget(device_group)
        main_layout.addWidget(algo_group)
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
        self.btn_health.clicked.connect(self._on_health_check)
        self.btn_play_test.clicked.connect(self._on_play_test)
        self.btn_connect.clicked.connect(self._on_connect_clicked)
        self.btn_save_csv.clicked.connect(self._on_save_csv)
        self.btn_clear_hist.clicked.connect(self.list_history.clear)

    def set_controller(self, controller) -> None:
        self.controller = controller

    # Display helpers
    def update_distance_display(self, distance_m: float, quality: float) -> None:
        self.label_distance.setText(f"Distance: {distance_m:.2f} m")
        self.label_quality.setText(f"Quality: {quality:.2f}")

    def update_displacement_display(self, displacement_m: float) -> None:
        self.label_displacement.setText(f"Displacement: {displacement_m:.2f} m")

    def add_history_item(self, distance_m: float, quality: float) -> None:
        self.list_history.addItem(f"{self.list_history.count()+1:03d}: {distance_m:.3f} m | q={quality:.2f}")
        self.list_history.scrollToBottom()

    def set_connection_status(self, text: str) -> None:
        self.label_conn.setText(f"Status: {text}")
        self._update_window_title_with_ip()

    def set_local_ips(self, ips: list[str], port: int) -> None:
        if ips:
            self.label_ips.setText("Local IPs: " + ", ".join(f"{ip}:{port}" for ip in ips))
        else:
            self.label_ips.setText("Local IPs: --")
        self._update_window_title_with_ip()

    def set_cycle_status(self, cycle_id: int, state: str) -> None:
        self.label_cycle.setText(f"Cycle: {cycle_id} | state: {state}")

    def _update_window_title_with_ip(self) -> None:
        ip_text = self.label_ips.text().replace("Local IPs:", "").strip()
        self.setWindowTitle(f"Anchor Acoustic Ranging [{ip_text}]")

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

    def populate_algorithms(self, names: list[str]) -> None:
        self.combo_algo.clear()
        self.combo_algo.addItems(names)

    def populate_devices(self, outputs: list[str], inputs: list[str]) -> None:
        self.combo_play.clear()
        self.combo_rec.clear()
        self.combo_play.addItems(outputs)
        self.combo_rec.addItems(inputs)

    # === Slots === #
    def _on_start_clicked(self) -> None:
        if self.controller:
            self.controller.start_measurement_loop()

    def _on_stop_clicked(self) -> None:
        if self.controller:
            self.controller.stop_measurement_loop()

    def _on_health_check(self) -> None:
        if self.controller:
            self.controller.run_health_check()

    def _on_play_test(self) -> None:
        if self.controller:
            self.controller.play_test_beacon()

    def _on_refresh_devices(self) -> None:
        if self.controller:
            self.controller.refresh_audio_devices()

    def _on_connect_clicked(self) -> None:
        if self.controller:
            self.controller.start_messaging(self.edit_host.text(), int(self.spin_port.value()))

    def _on_save_csv(self) -> None:
        if not self.controller:
            return
        path, _ = QtWidgets.QFileDialog.getSaveFileName(self, "Save CSV", "ranging_history.csv", "CSV Files (*.csv)")
        if path:
            self.controller.save_history_to_csv(path)
