# anchor_app.py
import tkinter as tk
from tkinter import ttk
import threading
import numpy as np
import sounddevice as sd
import config
import dsp_utils
import comms

class AnchorApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Anchor Node")  # EN
        self.root.geometry("800x600")
        
        self.is_running = False
        self.comm = comms.AnchorComms()
        
        # Signal Preparation
        self.chirp = dsp_utils.generate_chirp(config.CHIRP_DURATION, config.SAMPLE_RATE, config.F_START, config.F_END)
        silence_samples = int(config.ANCHOR_DELAY * config.SAMPLE_RATE)
        self.play_signal = np.concatenate([np.zeros(silence_samples), self.chirp])
        
        self._setup_ui()
        
    def _setup_ui(self):
        frame = ttk.Frame(self.root, padding="20")
        frame.pack(fill=tk.BOTH, expand=True)
        
        ttk.Label(frame, text="Status:").grid(row=0, column=0, sticky=tk.W) # EN
        self.status_var = tk.StringVar(value="Waiting to start...") # EN
        ttk.Label(frame, textvariable=self.status_var).grid(row=0, column=1, sticky=tk.W)
        
        import socket
        host_ip = socket.gethostbyname(socket.gethostname())
        ttk.Label(frame, text="Local IP:").grid(row=1, column=0, sticky=tk.W) # EN
        self.ip_var = tk.StringVar(value=host_ip)
        ttk.Label(frame, textvariable=self.ip_var).grid(row=1, column=1, sticky=tk.W)
        
        self.start_btn = ttk.Button(frame, text="Start Server", command=self.start_server) # EN
        self.start_btn.grid(row=2, column=0, columnspan=2, pady=10)
        
        self.log_text = tk.Text(frame, height=10, width=40)
        self.log_text.grid(row=3, column=0, columnspan=2)

    def log(self, msg):
        self.log_text.insert(tk.END, msg + "\n")
        self.log_text.see(tk.END)

    def start_server(self):
        self.start_btn.config(state=tk.DISABLED)
        self.is_running = True
        threading.Thread(target=self._server_loop, daemon=True).start()

    def _server_loop(self):
        try:
            self.comm.start_server()
            self.status_var.set(f"Listening on port {config.PORT}...") # EN
            self.log("Server started, waiting for Target...") # EN
            
            addr = self.comm.wait_for_client()
            self.status_var.set(f"Connected: {addr}") # EN
            self.log(f"Target {addr} connected") # EN
            
            while self.is_running:
                cmd = self.comm.recv_command()
                if not cmd:
                    break
                if cmd == "MEASURE":
                    self._perform_measurement()
                    
        except Exception as e:
            self.log(f"Comm Error: {e}") # EN
        finally:
            self.comm.close()
            self.start_btn.config(state=tk.NORMAL)
            self.status_var.set("Server stopped") # EN

    def _perform_measurement(self):
        try:
            # 1. Record and Play
            rec_samples = int(config.RECORD_DURATION * config.SAMPLE_RATE)
            play_buffer = np.zeros(rec_samples)
            play_len = len(self.play_signal)
            if play_len > rec_samples:
                play_buffer = self.play_signal[:rec_samples]
            else:
                play_buffer[:play_len] = self.play_signal
            
            recording = sd.playrec(play_buffer, samplerate=config.SAMPLE_RATE, channels=1, blocking=True)
            recording = recording.flatten()
            
            # 2. Signal Analysis
            peaks = dsp_utils.find_peaks_time(recording, self.chirp, config.SAMPLE_RATE)
            
            if len(peaks) < 2:
                self.log("Warning: Not enough peaks detected") # EN
                response = {"status": "error", "msg": "Peaks not found"}
            else:
                t_diff = peaks[1] - peaks[0]
                self.log(f"tB3 - tB1 = {t_diff:.4f}s")
                response = {"status": "ok", "delta_t": t_diff}
            
            # 3. Send Result
            self.comm.send_result(response)
            
        except Exception as e:
            self.log(f"Measurement error: {e}") # EN
            self.comm.send_result({"status": "error", "msg": str(e)})

if __name__ == "__main__":
    root = tk.Tk()
    app = AnchorApp(root)
    root.mainloop()