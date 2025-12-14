# target_app.py
import tkinter as tk
from tkinter import ttk
import threading
import numpy as np
import sounddevice as sd
import time
import matplotlib.pyplot as plt
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
import config
import dsp_utils
import comms

class TargetApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Target Device") # EN
        self.root.geometry("800x600")
        
        self.comm = comms.TargetComms()
        self.is_measuring = False
        
        # Signal Preparation
        self.chirp = dsp_utils.generate_chirp(config.CHIRP_DURATION, config.SAMPLE_RATE, config.F_START, config.F_END)
        rec_samples = int(config.RECORD_DURATION * config.SAMPLE_RATE)
        self.play_buffer = np.zeros(rec_samples)
        self.play_buffer[:len(self.chirp)] = self.chirp
        
        self._setup_ui()
        
    def _setup_ui(self):
        control_frame = ttk.Frame(self.root, padding="10")
        control_frame.pack(side=tk.LEFT, fill=tk.Y)
        
        ttk.Label(control_frame, text="Anchor IP:").pack(anchor=tk.W) # EN
        self.ip_entry = ttk.Entry(control_frame)
        self.ip_entry.insert(0, "127.0.0.1")
        self.ip_entry.pack(fill=tk.X, pady=5)
        
        self.connect_btn = ttk.Button(control_frame, text="Connect to Anchor", command=self.connect_anchor) # EN
        self.connect_btn.pack(fill=tk.X, pady=5)
        
        ttk.Separator(control_frame, orient=tk.HORIZONTAL).pack(fill=tk.X, pady=10)
        
        ttk.Label(control_frame, text="Calibration Offset (m):").pack(anchor=tk.W) # EN
        self.offset_var = tk.DoubleVar(value=0.0)
        ttk.Entry(control_frame, textvariable=self.offset_var).pack(fill=tk.X)
        
        self.measure_btn = ttk.Button(control_frame, text="Single Measure", command=self.measure_once, state=tk.DISABLED) # EN
        self.measure_btn.pack(fill=tk.X, pady=5)
        
        self.loop_btn = ttk.Button(control_frame, text="Continuous Measure (Loop)", command=self.toggle_loop, state=tk.DISABLED) # EN
        self.loop_btn.pack(fill=tk.X, pady=5)
        
        ttk.Separator(control_frame, orient=tk.HORIZONTAL).pack(fill=tk.X, pady=10)
        
        self.result_label = ttk.Label(control_frame, text="Distance: -- m", font=("Arial", 16, "bold")) # EN
        self.result_label.pack(pady=20)
        
        self.log_text = tk.Text(control_frame, height=10, width=30)
        self.log_text.pack(fill=tk.BOTH, expand=True)
        
        plot_frame = ttk.Frame(self.root)
        plot_frame.pack(side=tk.RIGHT, fill=tk.BOTH, expand=True)
        
        self.fig, (self.ax1, self.ax2) = plt.subplots(2, 1, figsize=(5, 4))
        self.fig.tight_layout(pad=3.0)
        self.canvas = FigureCanvasTkAgg(self.fig, master=plot_frame)
        self.canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)
        
    def log(self, msg):
        self.log_text.insert(tk.END, msg + "\n")
        self.log_text.see(tk.END)

    def connect_anchor(self):
        ip = self.ip_entry.get()
        try:
            self.comm.connect(ip)
            self.log(f"Connected to {ip}") # EN
            self.measure_btn.config(state=tk.NORMAL)
            self.loop_btn.config(state=tk.NORMAL)
            self.connect_btn.config(state=tk.DISABLED)
        except Exception as e:
            self.log(f"Connection failed: {e}") # EN

    def measure_once(self):
        threading.Thread(target=self._do_measure, daemon=True).start()

    def toggle_loop(self):
        if not self.is_measuring:
            self.is_measuring = True
            self.loop_btn.config(text="Stop Measuring") # EN
            threading.Thread(target=self._loop_measure, daemon=True).start()
        else:
            self.is_measuring = False
            self.loop_btn.config(text="Continuous Measure (Loop)") # EN

    def _loop_measure(self):
        while self.is_measuring:
            self._do_measure()
            time.sleep(0.1)

    def _do_measure(self):
        try:
            # 1. Send Command
            self.comm.send_command("MEASURE")
            
            # 2. Record/Play immediately
            recording = sd.playrec(self.play_buffer, samplerate=config.SAMPLE_RATE, channels=1, blocking=True)
            recording = recording.flatten()
            
            # 3. Receive Data from Anchor
            response = self.comm.recv_response()
            
            if not response or response["status"] == "error":
                msg = response['msg'] if response else "No response"
                self.log(f"Anchor Error: {msg}") # EN
                return

            delta_t_anchor = response["delta_t"]
            
            # 4. Analyze Local Signal
            peaks_time = dsp_utils.find_peaks_time(recording, self.chirp, config.SAMPLE_RATE)
            
            if len(peaks_time) < 2:
                self.log("Not enough local peaks detected") # EN
                self.root.after(0, lambda: self._update_plot(recording))
                return
                
            delta_t_target = peaks_time[1] - peaks_time[0]
            
            # 5. Calculate Distance
            dist = dsp_utils.calculate_distance(delta_t_target, delta_t_anchor, self.offset_var.get())
            
            # 6. Update UI
            self.root.after(0, lambda: self.result_label.config(text=f"Distance: {dist:.3f} m")) # EN
            self.root.after(0, lambda: self.log(f"Dt_A: {delta_t_target:.4f}, Dt_B: {delta_t_anchor:.4f}"))
            self.root.after(0, lambda: self._update_plot(recording))
            
        except Exception as e:
            self.log(f"Measurement Exception: {e}") # EN
            self.is_measuring = False
            self.root.after(0, lambda: self.loop_btn.config(text="Continuous Measure (Loop)")) # EN

    def _update_plot(self, audio_data):
        self.ax1.clear()
        self.ax2.clear()
        time_axis = np.linspace(0, len(audio_data)/config.SAMPLE_RATE, len(audio_data))
        self.ax1.plot(time_axis, audio_data)
        self.ax1.set_title("Recorded Audio Waveform") # EN
        
        corr = np.abs(np.correlate(audio_data, self.chirp, mode='full'))
        self.ax2.plot(corr)
        self.ax2.set_title("Cross-Correlation") # EN
        
        self.canvas.draw()

if __name__ == "__main__":
    root = tk.Tk()
    app = TargetApp(root)
    root.mainloop()