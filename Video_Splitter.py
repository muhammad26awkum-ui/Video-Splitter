import os
import re
import sys
import shutil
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
    # In a PyInstaller one-file build, bundled files are extracted to _MEIPASS.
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

class VideoSplitterApp:
    def __init__(self, root):
        self.root = root
        self.root.title(APP_TITLE)
        self.root.geometry("700x625")
        self.root.minsize(650, 590)
        self.process = None
        self.busy = False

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
                  wraplength=620).pack(anchor="w", pady=(10, 0))
        ttk.Label(settings, text="A new folder named after the video will be created beside the original video.",
                  foreground="#555", wraplength=620).pack(anchor="w", pady=(8, 0))

        action = ttk.Frame(outer)
        action.pack(fill="x", pady=(16, 8))
        self.start_btn = ttk.Button(action, text="Start splitting", command=self.start)
        self.start_btn.pack(side="left")
        self.cancel_btn = ttk.Button(action, text="Cancel", command=self.cancel, state="disabled")
        self.cancel_btn.pack(side="left", padx=8)
        self.status_var = tk.StringVar(value="Ready. Select a video to begin.")
        ttk.Label(outer, textvariable=self.status_var, wraplength=620).pack(anchor="w", pady=(4, 6))
        self.progress = ttk.Progressbar(outer, mode="indeterminate")
        self.progress.pack(fill="x")
        ttk.Label(outer, text="Tip: 720p and 480p reduce resolution and re-encode the video. The resulting size depends on the original video and its content.",
                  foreground="#666", wraplength=620).pack(anchor="w", pady=(12, 0))
        self.update_mode()
        self.quality_changed()

    def quality_changed(self, *_):
        quality = self.output_quality_var.get()
        if quality == "Original quality":
            self.quality_note_var.set(
                "Original quality keeps the source resolution and avoids quality-reducing compression. "
                "Fast cuts are quickest; accurate cuts re-encode at high quality."
            )
        elif quality.startswith("720p"):
            self.quality_note_var.set(
                "720p uses H.264 video compression (CRF 27) and AAC audio. It scales the video down only when needed."
            )
            self.cut_mode_var.set("accurate")
        else:
            self.quality_note_var.set(
                "480p uses stronger H.264 compression (CRF 29) and AAC audio. It scales the video down only when needed."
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
            messagebox.showerror("FFmpeg not found", "The FFmpeg component is missing. Please reinstall this application package.")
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

        quality_label = self.output_quality_var.get()
        if quality_label == "Original quality":
            output_quality = "original"
        elif quality_label.startswith("720p"):
            output_quality = "720p"
        else:
            output_quality = "480p"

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
        self.start_btn.configure(state="disabled")
        self.cancel_btn.configure(state="normal")
        self.progress.start(10)
        self.status_var.set("Preparing video…")
        threading.Thread(target=self.worker, args=(ffmpeg, video, out_dir, seconds, parts,
                                                   output_quality, cut_mode), daemon=True).start()

    def worker(self, ffmpeg, video, out_dir, seconds, parts, output_quality, cut_mode):
        try:
            if parts is not None:
                ffprobe = find_ffprobe(ffmpeg)
                if not ffprobe:
                    raise RuntimeError("The FFprobe component is missing.")
                probe_cmd = [ffprobe, "-v", "error", "-show_entries", "format=duration",
                             "-of", "default=noprint_wrappers=1:nokey=1", str(video)]
                result = subprocess.run(probe_cmd, capture_output=True, text=True, check=True)
                seconds = float(result.stdout.strip()) / parts

            output_pattern = str(out_dir / "clip_%03d.mp4")
            if output_quality == "original" and cut_mode == "fast":
                cmd = [ffmpeg, "-hide_banner", "-y", "-i", str(video), "-map", "0:v:0",
                       "-map", "0:a?", "-c", "copy", "-f", "segment",
                       "-segment_time", str(seconds), "-reset_timestamps", "1", output_pattern]
            else:
                cmd = [ffmpeg, "-hide_banner", "-y", "-i", str(video), "-map", "0:v:0",
                       "-map", "0:a?"]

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

                cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", crf,
                        "-c:a", "aac", "-b:a", audio_rate,
                        "-force_key_frames", f"expr:gte(t,n_forced*{seconds})",
                        "-f", "segment", "-segment_time", str(seconds),
                        "-reset_timestamps", "1", output_pattern]

            self.process = subprocess.Popen(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE,
                                            text=True, encoding="utf-8", errors="replace")
            _, stderr = self.process.communicate()
            if self.process.returncode != 0:
                raise RuntimeError(stderr[-2500:] or "FFmpeg reported an error.")
            clips = list(out_dir.glob("clip_*.mp4"))
            if not clips:
                raise RuntimeError("No clips were created. The selected file may not be supported.")
            self.root.after(0, self.finished, len(clips), str(out_dir))
        except Exception as exc:
            self.root.after(0, self.failed, str(exc))

    def finished(self, count, folder):
        self.busy = False
        self.process = None
        self.progress.stop()
        self.start_btn.configure(state="normal")
        self.cancel_btn.configure(state="disabled")
        self.status_var.set(f"Completed: {count} clip(s) created.\nSaved in: {folder}")
        messagebox.showinfo("Splitting complete", f"Created {count} clip(s).\n\nSaved in:\n{folder}")
        try:
            os.startfile(folder)
        except Exception:
            pass

    def failed(self, error):
        self.busy = False
        self.process = None
        self.progress.stop()
        self.start_btn.configure(state="normal")
        self.cancel_btn.configure(state="disabled")
        self.status_var.set("Splitting failed. See the error message.")
        messagebox.showerror("Splitting failed", error)

    def cancel(self):
        if self.process and self.process.poll() is None:
            self.process.terminate()
            self.status_var.set("Cancellation requested…")
        else:
            self.status_var.set("No active process to cancel.")

if __name__ == "__main__":
    root = tk.Tk()
    VideoSplitterApp(root)
    root.mainloop()
