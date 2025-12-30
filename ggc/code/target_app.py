# target_app.py
import tkinter as tk
from tkinter import ttk, messagebox
import threading
import time
import numpy as np
import sounddevice as sd
from matplotlib.figure import Figure
from matplotlib.backends.backend_tkagg import FigureCanvasTkAgg
import os
import json
import datetime

import config
import dsp_utils
import comms
import audio_io

class TargetApp:
    def __init__(self, root):
        self.root = root
        self.root.title("Target Node (Client) - Mono Engine")
        self.root.geometry("650x750")
        
        # 1. 初始化新音频引擎
        self.audio = audio_io.AudioEngine()
        self.audio.start()
        
        self.comm = comms.TargetComms()
        self.is_running_task = False
        self.stop_event = threading.Event()
        
        self.current_mode = None
        self.calib_results = []
        self.test_results = []
        
        self.chirp_own = dsp_utils.generate_chirp(config.TARGET_F_START, config.TARGET_F_END)
        self.chirp_anchor = dsp_utils.generate_chirp(config.ANCHOR_F_START, config.ANCHOR_F_END)
        
        self._setup_ui()
        self.root.protocol("WM_DELETE_WINDOW", self.on_close)
        
        # 启动波形刷新
        self._update_waveform_loop()

    # ... (_setup_ui, log, connect_anchor, start_calibration, start_auto_test 等保持不变) ...
    # 请直接复用之前的代码，不要修改逻辑，只替换 measure 相关的部分
    def _setup_ui(self):
        # 复用之前的 UI 代码
        frame = ttk.Frame(self.root, padding="10")
        frame.pack(fill=tk.BOTH, expand=True)
        ttk.Label(frame, text="Target Node (Client)", font=("Arial", 14, "bold")).pack(pady=5)
        conn_frame = ttk.Labelframe(frame, text="Connection Setup", padding="10")
        conn_frame.pack(fill=tk.X, pady=5)
        ttk.Label(conn_frame, text="Anchor IP:").pack(side=tk.LEFT)
        self.ip_entry = ttk.Entry(conn_frame, width=15)
        self.ip_entry.insert(0, "192.168.1.X")
        self.ip_entry.pack(side=tk.LEFT, padx=5)
        self.connect_btn = ttk.Button(conn_frame, text="Connect", command=self.connect_anchor)
        self.connect_btn.pack(side=tk.LEFT, padx=5)
        exp_frame = ttk.Labelframe(frame, text="Settings", padding="10")
        exp_frame.pack(fill=tk.X, pady=5)
        ttk.Label(exp_frame, text="Real Distance (m):").pack(side=tk.LEFT)
        self.real_dist_entry = ttk.Entry(exp_frame, width=10)
        self.real_dist_entry.insert(0, "1.0")
        self.real_dist_entry.pack(side=tk.LEFT, padx=5)
        ctrl_frame = ttk.Frame(frame)
        ctrl_frame.pack(pady=10)
        self.calib_btn = ttk.Button(ctrl_frame, text="Calibration (5x)", command=self.start_calibration, state=tk.DISABLED)
        self.calib_btn.pack(side=tk.LEFT, padx=5)
        self.auto_btn = ttk.Button(ctrl_frame, text="Auto Test (10x)", command=self.start_auto_test, state=tk.DISABLED)
        self.auto_btn.pack(side=tk.LEFT, padx=5)
        self.stop_btn = ttk.Button(ctrl_frame, text="STOP", command=self.stop_task, state=tk.DISABLED)
        self.stop_btn.pack(side=tk.LEFT, padx=5)
        self.result_label = ttk.Label(frame, text="Distance: -- m", font=("Arial", 20, "bold"), foreground="green")
        self.result_label.pack(pady=10)
        self.fig = Figure(figsize=(5, 3), dpi=100)
        self.ax = self.fig.add_subplot(111)
        self.canvas = FigureCanvasTkAgg(self.fig, master=frame)
        self.canvas.get_tk_widget().pack(fill=tk.BOTH, expand=True)
        self.log_text = tk.Text(frame, height=8)
        self.log_text.pack(fill=tk.X, pady=5)

    def log(self, msg):
        self.log_text.insert(tk.END, msg + "\n")
        self.log_text.see(tk.END)

    def connect_anchor(self):
        ip = self.ip_entry.get()
        try:
            self.log(f"Connecting to {ip}...")
            self.comm.connect(ip)
            self.log("Connected!")
            self.connect_btn.config(state=tk.DISABLED)
            self.calib_btn.config(state=tk.NORMAL)
            self.auto_btn.config(state=tk.NORMAL)
        except Exception as e:
            self.log(f"Connection Failed: {e}")

    def start_calibration(self):
        try:
            float(self.real_dist_entry.get())
        except ValueError:
            messagebox.showerror("Error", "Please enter a valid Real Distance first.")
            return
        self.current_mode = 'calibration'
        self.calib_results = []
        self._start_task_thread()

    def start_auto_test(self):
        dsp_utils.reload_calibration()
        if dsp_utils.is_calibration_default():
            self.log("Warning: No calibration data found.")
            self.log(">> Automatically regressing to BASIC (Raw) measurement.")
        self.current_mode = 'auto_test'
        self.test_results = []
        self._start_task_thread()

    def _start_task_thread(self):
        self.is_running_task = True
        self.stop_event.clear()
        self.calib_btn.config(state=tk.DISABLED)
        self.auto_btn.config(state=tk.DISABLED)
        self.stop_btn.config(state=tk.NORMAL)
        threading.Thread(target=self._task_worker, daemon=True).start()

    def stop_task(self):
        self.is_running_task = False
        self.stop_event.set()

    def _task_worker(self):
        counter = 0
        target_count = 0
        if self.current_mode == 'calibration':
            target_count = config.CALIBRATION_SAMPLES
            self.log(f"--- Starting Calibration ({target_count} samples) ---")
        elif self.current_mode == 'auto_test':
            target_count = 10
            self.log(f"--- Starting Auto Test ({target_count} samples) ---")
        while self.is_running_task and not self.stop_event.is_set():
            dist = self._run_measurement_cycle()
            if dist is not None:
                counter += 1
                if self.current_mode == 'calibration':
                    self.calib_results.append(dist)
                    self.log(f"Calib Sample {counter}/{target_count}: {dist:.4f}m (Raw)")
                elif self.current_mode == 'auto_test':
                    self.test_results.append(dist)
                    self.log(f"Test Sample {counter}/{target_count}: {dist:.4f}m")
                if counter >= target_count:
                    if self.current_mode == 'calibration':
                        self.process_calibration_data()
                    elif self.current_mode == 'auto_test':
                        self.save_auto_test_results()
                    self.stop_task()
                    break
            else:
                time.sleep(0.5)
        self.root.after(0, self._reset_buttons)

    def process_calibration_data(self):
        if not self.calib_results: return
        data = np.array(self.calib_results)
        median = np.median(data)
        valid_mask = np.abs(data - median) < config.CALIBRATION_DIFF_THRESHOLD
        clean_data = data[valid_mask]
        self.log(f"Raw: {data}")
        self.log(f"Filtered: {clean_data}")
        if len(clean_data) == 0:
            self.log("Error: All data points were outliers! Try again.")
            return
        avg_measured = np.mean(clean_data)
        real_dist = float(self.real_dist_entry.get())
        self.log(f"Final Pair -> Real: {real_dist:.4f}, Measured: {avg_measured:.4f}")
        self.save_raw_calibration_pair(real_dist, avg_measured)

    def save_raw_calibration_pair(self, real, measured):
        existing_data = []
        if os.path.exists(config.CALIBRATION_RAW_FILE):
            try:
                with open(config.CALIBRATION_RAW_FILE, 'r') as f:
                    existing_data = json.load(f)
            except: pass
        new_entry = {"real": real, "measured": measured, "timestamp": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S")}
        existing_data.append(new_entry)
        try:
            with open(config.CALIBRATION_RAW_FILE, 'w') as f:
                json.dump(existing_data, f, indent=4)
            self.log(f"Saved to {config.CALIBRATION_RAW_FILE}")
            messagebox.showinfo("Success", "Calibration data point saved!")
        except Exception as e:
            self.log(f"Save failed: {e}")

    def save_auto_test_results(self):
        if not os.path.exists(config.RESULT_DIR):
            os.makedirs(config.RESULT_DIR)
        timestamp = datetime.datetime.now().strftime("%Y%m%d_%H%M%S")
        base_filename = f"test_results_{timestamp}"
        raw_path = os.path.join(config.RESULT_DIR, f"{base_filename}.txt")
        stat_path = os.path.join(config.RESULT_DIR, f"{base_filename}_statistic.txt")
        try:
            with open(raw_path, 'w') as f:
                for val in self.test_results:
                    f.write(f"{val}\n")
            real_dist = float(self.real_dist_entry.get())
            measured_arr = np.array(self.test_results)
            absolute_errors = np.abs(measured_arr - real_dist)
            mean_error = np.mean(absolute_errors)
            var_error = np.var(absolute_errors)
            with open(stat_path, 'w') as f:
                f.write(f"Real Distance: {real_dist}\n")
                f.write(f"Mean Absolute Error: {mean_error}\n")
                f.write(f"Variance of Absolute Error: {var_error}\n")
                if dsp_utils.is_calibration_default():
                    f.write("NOTE: Data was NOT calibrated (Basic Regression).\n")
            self.log(f"Saved stats to {stat_path}")
        except Exception as e:
            self.log(f"Save stats failed: {e}")

    def _reset_buttons(self):
        self.calib_btn.config(state=tk.NORMAL)
        self.auto_btn.config(state=tk.NORMAL)
        self.stop_btn.config(state=tk.DISABLED)

    def _run_measurement_cycle(self):
        try:
            if not self.comm.wait_for_server_ready(): return None
            
            mode_flag = "CALIB" if self.current_mode == 'calibration' else "TEST"
            self.comm.send_ready(mode=mode_flag)
            
            # [修改] 使用 AudioEngine
            # 注意：Target 需要等待 TARGET_WAIT_TIME 后再播放，这里通过 delay_seconds 实现
            raw_recording = self.audio.measure_precision_sequence(
                signal_to_play=self.chirp_own * config.PLAY_GAIN, 
                delay_seconds=config.TARGET_WAIT_TIME, 
                rec_duration_seconds=config.RECORD_DURATION
            )
            
            if len(raw_recording) == 0: return None

            # [修改] 带通滤波寻峰
            t_anchor = dsp_utils.find_peak_ncc(
                raw_recording, self.chirp_anchor, 
                min_delay_sec=config.BLIND_ZONE_DURATION,
                f_range=(config.ANCHOR_F_START, config.ANCHOR_F_END)
            )
            t_own = dsp_utils.find_peak_ncc(
                raw_recording, self.chirp_own, 
                min_delay_sec=config.BLIND_ZONE_DURATION,
                f_range=(config.TARGET_F_START, config.TARGET_F_END)
            )
            
            delta_target = t_own - t_anchor
            self.comm.send_delta_target(delta_target)
            
            dist = self.comm.recv_final_distance()
            if dist is not None:
                self.root.after(0, lambda: self.result_label.config(text=f"Distance: {dist:.3f} m"))
                return dist
            return None
        except Exception as e:
            self.log(f"Error: {e}")
            return None

    def _update_waveform_loop(self):
        if not self.is_running_task and not self.current_mode: 
            # 只有在空闲时才更新监控波形，避免抢占UI资源
            try:
                data = None
                while not self.audio.rx_queue.empty():
                    data = self.audio.rx_queue.get_nowait()
                if data is not None:
                    self.ax.clear()
                    self.ax.plot(data[::10], color='orange', alpha=0.5)
                    self.ax.set_title("Real-time Monitor")
                    self.canvas.draw()
            except: pass
        self.root.after(100, self._update_waveform_loop)

    def on_close(self):
        self.is_running_task = False
        self.stop_event.set()
        self.audio.stop()
        self.comm.close()
        self.root.destroy()

if __name__ == "__main__":
    root = tk.Tk()
    app = TargetApp(root)
    root.mainloop()