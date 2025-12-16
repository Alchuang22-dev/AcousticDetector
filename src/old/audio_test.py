import sys
import numpy as np
import sounddevice as sd
from PySide6 import QtWidgets, QtCore

# ----------------------------------------------------
# 1. 模拟您的 AudioConfig 和 AudioIO
#    请确保您的 AudioIO.py 文件在可导入的路径中！
# ----------------------------------------------------
class MinimalConfig:
    """Mock AudioConfig for testing."""
    def __init__(self, sr=48000, channels=1, play_dev=None):
        self.sample_rate = sr
        self.channels = channels
        self.playback_device = play_dev
        self.record_device = None

# 假设您的 AudioIO 导入自 core.audio_io，
# 并且已经禁用了 play_blocking 中的 warm-up 逻辑。
from core.audio_io import AudioIO


# ----------------------------------------------------
# 2. 信号生成
# ----------------------------------------------------
def generate_test_tone(duration_s=0.2, freq=2000.0, sr=48000, amp=0.5):
    """Generates a simple sine wave for audible testing."""
    t = np.linspace(0.0, duration_s, int(sr * duration_s), endpoint=False)
    samples = amp * np.sin(2.0 * np.pi * freq * t)
    return samples.astype(np.float32)


# ----------------------------------------------------
# 3. PySide6 GUI
# ----------------------------------------------------
class AudioTestWindow(QtWidgets.QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle("Qt Sounddevice Isolation Test")
        self.audio_cfg = MinimalConfig()
        self.test_samples = generate_test_tone(sr=self.audio_cfg.sample_rate)
        
        central = QtWidgets.QWidget()
        layout = QtWidgets.QVBoxLayout(central)
        
        self.log_text = QtWidgets.QTextEdit()
        self.log_text.setReadOnly(True)
        self.log_text.setFixedHeight(200)

        # Test A: Direct sounddevice (anchor_example style)
        btn_direct = QtWidgets.QPushButton("Test A: Direct sd.play()")
        btn_direct.clicked.connect(self._test_a_direct_sd)
        
        # Test B: AudioIO Wrapper (controller style)
        btn_audio_io = QtWidgets.QPushButton("Test B: AudioIO.play_blocking()")
        btn_audio_io.clicked.connect(self._test_b_audio_io)
        
        # Test C: Device Check
        btn_device_check = QtWidgets.QPushButton("Test C: Check Devices")
        btn_device_check.clicked.connect(self._test_c_check_devices)

        layout.addWidget(self.log_text)
        layout.addWidget(btn_direct)
        layout.addWidget(btn_audio_io)
        layout.addWidget(btn_device_check)
        
        self.setCentralWidget(central)
        self._log("Ready. Please ensure speakers are on.")

    def _log(self, msg):
        self.log_text.append(f"[{QtCore.QDateTime.currentDateTime().toString('HH:mm:ss')}] {msg}")

    # --- Test A: Direct sounddevice ---
    def _test_a_direct_sd(self):
        """Test: Use sd.play() and sd.wait() directly (anchor_example behavior)"""
        try:
            self._log("TEST A: Starting direct sd.play()...")
            # 使用默认设备
            sd.play(self.test_samples, self.audio_cfg.sample_rate)
            sd.wait()
            self._log("TEST A: Done playing.")
        except Exception as e:
            self._log(f"TEST A ERROR: {e}")

    # --- Test B: AudioIO Wrapper ---
    def _test_b_audio_io(self):
        """Test: Use the AudioIO wrapper (controller behavior)"""
        try:
            self._log("TEST B: Starting AudioIO.play_blocking()...")
            audio = AudioIO(self.audio_cfg)
            audio.play_blocking(self.test_samples)
            audio.close()
            self._log("TEST B: Done playing.")
        except Exception as e:
            self._log(f"TEST B ERROR: {e}")
            
    # --- Test C: Device Check ---
    def _test_c_check_devices(self):
        """Test: Check sounddevice configuration"""
        try:
            self._log("TEST C: Inspecting sounddevice...")
            
            # 打印默认设备
            out_idx, in_idx = sd.default.device
            self._log(f"Default devices (out/in): {sd.default.device}")
            
            # 打印所有设备
            devices = sd.query_devices()
            self._log("Available Devices:")
            for i, dev in enumerate(devices):
                is_default_out = " <-- DEFAULT OUT" if i == out_idx else ""
                is_default_in = " <-- DEFAULT IN" if i == in_idx else ""
                self._log(f"  {i}: {dev['name']} ({dev['hostapi']}) MaxOut={dev['max_output_channels']}{is_default_out}{is_default_in}")
                
            # 尝试显式播放到默认输出设备（索引 1）
            try:
                self._log(f"TEST C: Starting explicit sd.play() on default index {out_idx}...")
                sd.play(self.test_samples, self.audio_cfg.sample_rate, device=out_idx)
                sd.wait()
                self._log("TEST C: Explicit play done.")
            except Exception as e:
                 self._log(f"TEST C Explicit Play ERROR: {e}")

        except Exception as e:
            self._log(f"TEST C ERROR: {e}")


def main():
    app = QtWidgets.QApplication(sys.argv)
    window = AudioTestWindow()
    window.show()
    sys.exit(app.exec())

if __name__ == "__main__":
    # Ensure matplotlib doesn't interfere with QT/sounddevice if imported elsewhere
    try:
        import matplotlib
        matplotlib.use('Agg')
    except ImportError:
        pass
        
    main()