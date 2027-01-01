import os
import re
import sys
import shutil
import time
import threading
import subprocess
import tkinter as tk
from tkinter import ttk, filedialog, messagebox
from pathlib import Path

APP_TITLE = "Video Splitter"
VIDEO_TYPES = [
    ("Video files", "*.mp4 *.mkv *.mov *.avi *.wmv *.flv *.webm *.m4v *.mpeg *.mpg"),
    ("All files", "*.*"),
]

def app_directory():
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)
    return Path(__file__).resolve().parent

def find_ffmpeg():
    here = app_directory()
    candidates = [here / "ffmpeg.exe", here / "ffmpeg" / "bin" / "ffmpeg.exe",
                  here / "bin" / "ffmpeg.exe", Path(sys.executable).resolve().parent / "ffmpeg.exe"]
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    return shutil.which("ffmpeg")

def find_ffprobe(ffmpeg):
    here = app_directory()
    candidates = [here / "ffprobe.exe", here / "ffmpeg" / "bin" / "ffprobe.exe",
                  here / "bin" / "ffprobe.exe", Path(ffmpeg).with_name("ffprobe.exe")]
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    return shutil.which("ffprobe")

def safe_folder_name(name):
    name = re.sub(r'[<>:"/\\|?*]+', "_", name).strip(" .")
    return name or "Video"

def format_time(value):
    if value is None or value < 0:
        return "Calculating…"
    value = int(value)
    hours, rem = divmod(value, 3600)
    minutes, seconds = divmod(rem, 60)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d}"

def probe_duration(ffmpeg, video):
    ffprobe = find_ffprobe(ffmpeg)
    if not ffprobe:
        raise RuntimeError("FFprobe is missing. Please rebuild the application using the supplied GitHub Actions workflow.")
    cmd = [ffprobe, "-v", "error", "-show_entries", "format=duration",
           "-of", "default=noprint_wrappers=1:nokey=1", str(video)]
    result = subprocess.run(cmd, capture_output=True, text=True, check=True)
    duration = float(result.stdout.strip())
    if duration <= 0:
        raise RuntimeError("Could not determine the video duration.")
    return duration

class VideoSplitterApp:
    def __init__(self, root):
        self.root = root
        self.root.title(APP_TITLE)
        self.root.geometry("720x700")
        self.root.minsize(660, 650)
        self.process = None
        self.busy = False
        self.started_at = None
        self.total_duration = 0.0
        self.last_percent = 0.0

        style = ttk.Style()
        try:
            style.theme_use("vista")
        except tk.TclError:
            pass

        outer = ttk.Frame(root, padding=18)
        outer.pack(fill="both", expand=True)
        ttk.Label(outer, text="Video Splitter", font=("Segoe UI", 20, "bold")).pack(anchor="w")
        ttk.Label(outer, text="Split a large video into smaller clips, with optional file-size reduction.",
                  foreground="#555").pack(anchor="w", pady=(2, 16))

        file_box = ttk.LabelFrame(outer, text="1. Select video", padding=12)
        file_box.pack(fill="x")
        self.file_var = tk.StringVar()
        file_row = ttk.Frame(file_box)
        file_row.pack(fill="x")
        ttk.Entry(file_row, textvariable=self.file_var).pack(side="left", fill="x", expand=True)
        ttk.Button(file_row, text="Browse…", command=self.browse).pack(side="left", padx=(8, 0))

        mode_box = ttk.LabelFrame(outer, text="2. Choose how to split", padding=12)
        mode_box.pack(fill="x", pady=12)
        self.mode_var = tk.StringVar(value="duration")
        radios = ttk.Frame(mode_box)
        radios.pack(anchor="w")
        ttk.Radiobutton(radios, text="Clips of a specified duration", variable=self.mode_var,
                        value="duration", command=self.update_mode).pack(side="left", padx=(0, 18))
        ttk.Radiobutton(radios, text="A specified number of equal parts", variable=self.mode_var,
                        value="parts", command=self.update_mode).pack(side="left")
        input_row = ttk.Frame(mode_box)
        input_row.pack(fill="x", pady=(12, 0))
        self.duration_frame = ttk.Frame(input_row)
        ttk.Label(self.duration_frame, text="Clip duration:").pack(side="left")
        self.duration_var = tk.StringVar(value="10")
        ttk.Entry(self.duration_frame, textvariable=self.duration_var, width=8).pack(side="left", padx=6)
        ttk.Label(self.duration_frame, text="minutes").pack(side="left")
        self.parts_frame = ttk.Frame(input_row)
        ttk.Label(self.parts_frame, text="Number of parts:").pack(side="left")
        self.parts_var = tk.StringVar(value="6")
        ttk.Entry(self.parts_frame, textvariable=self.parts_var, width=8).pack(side="left", padx=6)
        ttk.Label(self.parts_frame, text="parts").pack(side="left")

        settings = ttk.LabelFrame(outer, text="3. Output quality and cut precision", padding=12)
        settings.pack(fill="x")
        quality_row = ttk.Frame(settings)
        quality_row.pack(fill="x", anchor="w")
        ttk.Label(quality_row, text="Output quality:").pack(side="left")
        self.output_quality_var = tk.StringVar(value="original")
        self.quality_combo = ttk.Combobox(
            quality_row, textvariable=self.output_quality_var, state="readonly", width=28,
            values=("Original quality", "720p - smaller file", "480p - much smaller file")
        )
        self.quality_combo.current(0)
        self.quality_combo.pack(side="left", padx=(10, 0))
        self.output_quality_var.trace_add("write", self.quality_changed)

        ttk.Label(settings, text="Cut precision:").pack(anchor="w", pady=(12, 3))
        self.cut_mode_var = tk.StringVar(value="fast")
        ttk.Radiobutton(settings, text="Fast cuts (quick; boundaries may move to nearby keyframes)",
                        variable=self.cut_mode_var, value="fast").pack(anchor="w")
        ttk.Radiobutton(settings, text="More accurate cuts (re-encodes; takes longer)",
                        variable=self.cut_mode_var, value="accurate").pack(anchor="w", pady=(5, 0))
        self.quality_note_var = tk.StringVar()
        ttk.Label(settings, textvariable=self.quality_note_var, foreground="#555",
                  wraplength=650).pack(anchor="w", pady=(10, 0))
        ttk.Label(settings, text="A new folder named after the video will be created beside the original video.",
                  foreground="#555", wraplength=650).pack(anchor="w", pady=(8, 0))

        action = ttk.Frame(outer)
        action.pack(fill="x", pady=(16, 8))
        self.start_btn = ttk.Button(action, text="Start splitting", command=self.start)
        self.start_btn.pack(side="left")
        self.cancel_btn = ttk.Button(action, text="Cancel", command=self.cancel, state="disabled")
        self.cancel_btn.pack(side="left", padx=8)

        progress_box = ttk.LabelFrame(outer, text="Processing progress", padding=12)
        progress_box.pack(fill="x", pady=(8, 0))
        self.status_var = tk.StringVar(value="Ready. Select a video to begin.")
        ttk.Label(progress_box, textvariable=self.status_var, wraplength=650).pack(anchor="w", pady=(0, 8))
        self.progress = ttk.Progressbar(progress_box, mode="determinate", maximum=100, value=0)
        self.progress.pack(fill="x")
        stats = ttk.Frame(progress_box)
        stats.pack(fill="x", pady=(8, 0))
        self.percent_var = tk.StringVar(value="0%")
        self.elapsed_var = tk.StringVar(value="Elapsed: 00:00:00")
        self.remaining_var = tk.StringVar(value="Remaining: —")
        ttk.Label(stats, textvariable=self.percent_var, font=("Segoe UI", 11, "bold")).pack(side="left")
        ttk.Label(stats, textvariable=self.elapsed_var).pack(side="left", padx=(22, 0))
        ttk.Label(stats, textvariable=self.remaining_var).pack(side="right")
        ttk.Label(outer, text="Tip: Fast cuts with Original quality are quickest because they do not re-encode the video. 720p and 480p re-encode to reduce file size.",
                  foreground="#666", wraplength=650).pack(anchor="w", pady=(12, 0))
        self.update_mode()
        self.quality_changed()

    def quality_changed(self, *_):
        quality = self.output_quality_var.get()
        if quality == "Original quality":
            self.quality_note_var.set(
                "Original quality keeps the source resolution. Fast cuts copy the original streams; accurate cuts re-encode."
            )
        elif quality.startswith("720p"):
            self.quality_note_var.set(
                "720p uses H.264 compression (CRF 27) and AAC audio. It scales down only when needed. Re-encoding is required."
            )
            self.cut_mode_var.set("accurate")
        else:
            self.quality_note_var.set(
                "480p uses stronger H.264 compression (CRF 29) and AAC audio. It scales down only when needed. Re-encoding is required."
            )
            self.cut_mode_var.set("accurate")

    def browse(self):
        path = filedialog.askopenfilename(title="Choose a video", filetypes=VIDEO_TYPES)
        if path:
            self.file_var.set(path)

    def update_mode(self):
        self.duration_frame.pack_forget()
        self.parts_frame.pack_forget()
        (self.duration_frame if self.mode_var.get() == "duration" else self.parts_frame).pack(anchor="w")

    def start(self):
        if self.busy:
            return
        video = Path(self.file_var.get().strip().strip('"'))
        if not video.is_file():
            messagebox.showerror("Video not selected", "Please browse and select a valid video file.")
            return
        ffmpeg = find_ffmpeg()
        if not ffmpeg:
            messagebox.showerror("FFmpeg not found", "The FFmpeg component is missing. Please rebuild this application package.")
            return

        if self.mode_var.get() == "duration":
            try:
                seconds = float(self.duration_var.get()) * 60
                if seconds <= 0:
                    raise ValueError
            except ValueError:
                messagebox.showerror("Invalid duration", "Enter a duration in minutes greater than zero.")
                return
            parts = None
        else:
            try:
                parts = int(self.parts_var.get())
                if parts < 2:
                    raise ValueError
            except ValueError:
                messagebox.showerror("Invalid number", "Enter a whole number of parts (at least 2).")
                return
            seconds = None

        q = self.output_quality_var.get()
        output_quality = "original" if q == "Original quality" else ("720p" if q.startswith("720p") else "480p")
        cut_mode = self.cut_mode_var.get()
        if output_quality != "original":
            cut_mode = "accurate"

        out_dir = video.parent / (safe_folder_name(video.stem) + "_clips")
        if out_dir.exists() and any(out_dir.iterdir()):
            if not messagebox.askyesno("Output folder exists",
                f"The folder already contains files:\n{out_dir}\n\nFiles with matching names may be overwritten. Continue?"):
                return
        out_dir.mkdir(exist_ok=True)

        self.busy = True
        self.started_at = time.monotonic()
        self.total_duration = 0.0
        self.last_percent = 0.0
        self.progress.configure(value=0)
        self.percent_var.set("0%")
        self.elapsed_var.set("Elapsed: 00:00:00")
        self.remaining_var.set("Remaining: Calculating…")
        self.start_btn.configure(state="disabled")
        self.cancel_btn.configure(state="normal")
        self.status_var.set("Checking video and preparing FFmpeg…")
        threading.Thread(target=self.worker, args=(ffmpeg, video, out_dir, seconds, parts,
                                                   output_quality, cut_mode), daemon=True).start()
        self.update_clock()

    def update_clock(self):
        if not self.busy or self.started_at is None:
            return
        elapsed = time.monotonic() - self.started_at
        self.elapsed_var.set("Elapsed: " + format_time(elapsed))
        self.root.after(500, self.update_clock)

    def report_progress(self, media_seconds, total, stage):
        if total <= 0:
            return
        percent = max(0.0, min(99.5, media_seconds / total * 100.0))
        elapsed = max(0.01, time.monotonic() - self.started_at)
        speed = media_seconds / elapsed if media_seconds > 0 else 0
        remaining = (total - media_seconds) / speed if speed > 0 else None
        self.root.after(0, self.apply_progress, percent, remaining, stage)

    def apply_progress(self, percent, remaining, stage):
        if not self.busy:
            return
        self.last_percent = max(self.last_percent, percent)
        self.progress.configure(value=self.last_percent)
        self.percent_var.set(f"{self.last_percent:.1f}%")
        self.remaining_var.set("Remaining: " + format_time(remaining))
        self.status_var.set(stage)

    def worker(self, ffmpeg, video, out_dir, seconds, parts, output_quality, cut_mode):
        try:
            total = probe_duration(ffmpeg, video)
            if parts is not None:
                seconds = total / parts
            self.total_duration = total
            self.root.after(0, self.status_var.set, "Starting FFmpeg…")
            output_pattern = str(out_dir / "clip_%03d.mp4")

            if output_quality == "original" and cut_mode == "fast":
                cmd = [ffmpeg, "-hide_banner", "-y", "-i", str(video), "-map", "0:v:0",
                       "-map", "0:a?", "-c", "copy", "-f", "segment",
                       "-segment_time", str(seconds), "-reset_timestamps", "1", output_pattern]
                stage = "Splitting without re-encoding (fast mode)…"
            else:
                cmd = [ffmpeg, "-hide_banner", "-y", "-i", str(video), "-map", "0:v:0", "-map", "0:a?"]
                if output_quality == "720p":
                    max_width, max_height, crf, audio_rate = "1280", "720", "27", "112k"
                elif output_quality == "480p":
                    max_width, max_height, crf, audio_rate = "854", "480", "29", "96k"
                else:
                    max_width, max_height, crf, audio_rate = None, None, "18", "192k"
                if output_quality != "original":
                    scale_filter = (
                        f"scale=w='min({max_width},iw)':h='min({max_height},ih)':"
                        "force_original_aspect_ratio=decrease:force_divisible_by=2"
                    )
                    cmd += ["-vf", scale_filter]
                cmd += ["-c:v", "libx264", "-preset", "ultrafast", "-crf", crf,
                        "-c:a", "aac", "-b:a", audio_rate,
                        "-force_key_frames", f"expr:gte(t,n_forced*{seconds})",
                        "-f", "segment", "-segment_time", str(seconds),
                        "-reset_timestamps", "1", output_pattern]
                stage = "Re-encoding with the faster ultrafast preset…"

            cmd[1:1] = ["-progress", "pipe:1", "-nostats"]
            self.process = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                            text=True, encoding="utf-8", errors="replace", bufsize=1)
            error_lines = []
            last_media_time = 0.0
            for line in self.process.stdout:
                line = line.strip()
                if line:
                    error_lines.append(line)
                    if len(error_lines) > 35:
                        error_lines.pop(0)
                if line.startswith("out_time_ms="):
                    try:
                        last_media_time = int(line.split("=", 1)[1]) / 1_000_000
                        self.report_progress(last_media_time, total, stage)
                    except ValueError:
                        pass
                elif line.startswith("out_time="):
                    try:
                        h, m, s = line.split("=", 1)[1].split(":")
                        last_media_time = int(h) * 3600 + int(m) * 60 + float(s)
                        self.report_progress(last_media_time, total, stage)
                    except (ValueError, TypeError):
                        pass
            return_code = self.process.wait()
            if return_code != 0:
                raise RuntimeError("\n".join(error_lines[-18:]) or "FFmpeg reported an error.")
            clips = list(out_dir.glob("clip_*.mp4"))
            if not clips:
                raise RuntimeError("No clips were created. The selected file may not be supported.")
            self.root.after(0, self.finished, len(clips), str(out_dir))
        except Exception as exc:
            self.root.after(0, self.failed, str(exc))

    def finished(self, count, folder):
        self.busy = False
        self.process = None
        self.progress.configure(value=100)
        self.percent_var.set("100%")
        self.remaining_var.set("Remaining: 00:00:00")
        self.start_btn.configure(state="normal")
        self.cancel_btn.configure(state="disabled")
        self.status_var.set(f"Completed successfully: {count} clip(s) created.\nSaved in: {folder}")
        messagebox.showinfo("Splitting complete", f"Created {count} clip(s).\n\nSaved in:\n{folder}")
        try:
            os.startfile(folder)
        except Exception:
            pass

    def failed(self, error):
        self.busy = False
        self.process = None
        self.start_btn.configure(state="normal")
        self.cancel_btn.configure(state="disabled")
        self.status_var.set("Splitting failed or was cancelled.")
        messagebox.showerror("Splitting failed", error)

    def cancel(self):
        if self.process and self.process.poll() is None:
            self.status_var.set("Cancellation requested…")
            try:
                self.process.terminate()
            except Exception:
                pass
        else:
            self.status_var.set("Preparing; cancellation will be available once FFmpeg starts.")

if __name__ == "__main__":
    root = tk.Tk()
    VideoSplitterApp(root)
    root.mainloop()
