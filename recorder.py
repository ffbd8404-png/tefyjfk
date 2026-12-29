"""Lightweight Windows screen recorder and screenshot tool.

Needs: FFmpeg 6+ (winget install Gyan.FFmpeg), pip install pyaudiowpatch
Run:   python recorder.py
Keys:  Ctrl+Alt+R start/stop, Ctrl+Alt+P pause/resume, Ctrl+Alt+S screenshot
"""

from __future__ import annotations

import ctypes
import os
import queue
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
import wave
from ctypes import wintypes
from dataclasses import dataclass
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Callable

try:
    import pyaudiowpatch as pyaudio
except ImportError:
    pyaudio = None

OUT_DIR = Path.home() / "Videos" / "Recordings"
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)

HARDWARE_QUALITY = {
    "h264_nvenc": ["-preset", "p5", "-rc", "vbr", "-cq", "16", "-b:v", "0"],
    "h264_qsv": ["-global_quality", "16"],
    "h264_amf": ["-rc", "cqp", "-qp_i", "16", "-qp_p", "16"],
}
SOFTWARE_QUALITY = ["-preset", "veryfast", "-crf", "18"]

SIZE_LEVELS = {
    "Balanced": (40, 0, "32k"),
    "Small": (50, 0, "32k"),
    "Tiny": (55, 15, "24k"),
}

# sRGB color space with FULL (PC) range prevents washed-out colors and color crushing
COLOR_PROFILE = [
    "-colorspace", "bt709", "-color_primaries", "bt709",
    "-color_trc", "iec61966-2-1", "-color_range", "pc",
]


@dataclass(frozen=True)
class Area:
    x: int
    y: int
    w: int
    h: int

    def clipped(self, width: int, height: int) -> Area:
        x, y = max(self.x, 0), max(self.y, 0)
        w = (min(self.x + self.w, width) - x) // 2 * 2
        h = (min(self.y + self.h, height) - y) // 2 * 2
        if w < 64 or h < 64:
            raise ValueError("Selected area is too small or not on the main monitor.")
        return Area(x, y, w, h)


def ffmpeg_path() -> str:
    local = Path(sys.argv[0]).resolve().with_name("ffmpeg.exe")
    found = str(local) if local.exists() else shutil.which("ffmpeg")
    if not found:
        raise FileNotFoundError("FFmpeg not found. Run: winget install Gyan.FFmpeg")
    return found


def run_ffmpeg(args: list[str]) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [ffmpeg_path(), "-hide_banner", "-loglevel", "error", "-y", *args],
        capture_output=True, text=True, errors="replace", creationflags=NO_WINDOW,
    )


def pick_encoder() -> str:
    for name in HARDWARE_QUALITY:
        probe = ["-f", "lavfi", "-i", "color=s=640x360:r=30", "-frames:v", "5",
                 "-c:v", name, "-f", "null", "-"]
        if run_ffmpeg(probe).returncode == 0:
            return name
    return "libx264"


def auto_profile(encoder: str, width: int, height: int) -> tuple[int, int]:
    started = time.monotonic()
    result = run_ffmpeg([
        "-f", "lavfi", "-i", f"testsrc2=s={width}x{height}:r=60", "-frames:v", "90",
        "-pix_fmt", "yuv420p" if encoder == "libx264" else "nv12", "-c:v", encoder,
        *HARDWARE_QUALITY.get(encoder, SOFTWARE_QUALITY), "-f", "null", "-"])
    speed = 90 / (time.monotonic() - started)
    if result.returncode == 0 and speed >= 150:
        return 60, height
    if result.returncode == 0 and speed >= 45:
        return 30, height
    return 30, min(height, 720)


def ddagrab_works() -> bool:
    probe = ["-f", "lavfi", "-i", "ddagrab=framerate=30,hwdownload,format=bgra",
             "-frames:v", "1", "-f", "null", "-"]
    return run_ffmpeg(probe).returncode == 0


def source_args(area: Area, fps: int, use_dda: bool) -> list[str]:
    if use_dda:
        graph = (f"ddagrab=output_idx=0:framerate={fps}:video_size={area.w}x{area.h}"
                 f":offset_x={area.x}:offset_y={area.y},hwdownload,format=bgra")
        return ["-f", "lavfi", "-i", graph]
    return ["-f", "gdigrab", "-framerate", str(fps), "-offset_x", str(area.x),
            "-offset_y", str(area.y), "-video_size", f"{area.w}x{area.h}",
            "-i", "desktop"]


def video_filter(brightness: int, contrast: int, pixel_format: str, max_height: int, actual_height: int) -> str:
    """Ensures sharp scaling and prevents color bleeding via accurate rounding and full chroma."""
    steps = []
    # Force PC range and bt709 matrix to prevent color shifting (e.g., purple turning reddish)
    base_flags = "out_color_matrix=bt709:out_range=pc:flags=accurate_rnd+full_chroma_int"
    
    if actual_height > max_height:
        # Lanczos is the sharpest resampling algorithm for downscaling text/UI
        steps.append(f"scale=-2:{max_height}:out_color_matrix=bt709:out_range=pc:flags=lanczos+accurate_rnd+full_chroma_int")
    else:
        # Apply color space conversion even if not scaling, to guarantee correct mapping
        steps.append(f"scale={base_flags}")
        
    steps.append(f"format={pixel_format}")
    
    if brightness or contrast:
        steps.append(f"eq=brightness={brightness / 200}:contrast={1 + contrast / 100}")
        
    return ",".join(steps)


class AudioTrack:
    def __init__(self, engine: "pyaudio.PyAudio", device: dict, path: Path) -> None:
        channels = int(device["maxInputChannels"])
        rate = int(device["defaultSampleRate"])
        self.path = path
        self.wav = wave.open(str(path), "wb")
        self.wav.setnchannels(channels)
        self.wav.setsampwidth(2)
        self.wav.setframerate(rate)
        self.started = time.monotonic()
        self.stream = engine.open(
            format=pyaudio.paInt16, channels=channels, rate=rate, input=True,
            input_device_index=device["index"], stream_callback=self._write,
        )

    def _write(self, data: bytes, *_: object) -> tuple[None, int]:
        self.wav.writeframes(data)
        return None, pyaudio.paContinue

    def close(self) -> None:
        self.stream.stop_stream()
        self.stream.close()
        self.wav.close()


class Audio:
    def __init__(self, folder: Path, system: bool, mic: bool) -> None:
        self.tracks: list[AudioTrack] = []
        self.silence = None
        self.engine = pyaudio.PyAudio()
        try:
            if system:
                self._keep_loopback_alive()
                device = self.engine.get_default_wasapi_loopback()
                self.tracks.append(
                    AudioTrack(self.engine, device, folder / "system.wav"))
            if mic:
                host = self.engine.get_host_api_info_by_type(pyaudio.paWASAPI)
                device = self.engine.get_device_info_by_index(
                    host["defaultInputDevice"])
                self.tracks.append(AudioTrack(self.engine, device, folder / "mic.wav"))
        except (OSError, LookupError):
            self.close()
            raise

    def _keep_loopback_alive(self) -> None:
        device = self.engine.get_default_output_device_info()
        channels = int(device["maxOutputChannels"])
        self.silence = self.engine.open(
            format=pyaudio.paInt16, channels=channels,
            rate=int(device["defaultSampleRate"]), output=True,
            output_device_index=device["index"],
            stream_callback=lambda _i, frames, *_: (
                bytes(frames * channels * 2), pyaudio.paContinue),
        )

    def close(self) -> None:
        for track in self.tracks:
            track.close()
        if self.silence:
            self.silence.close()
        self.engine.terminate()


@dataclass(frozen=True)
class Settings:
    area: Area
    fps: int
    encoder: str
    use_dda: bool
    brightness: int
    contrast: int
    system: bool
    mic: bool
    high_quality: bool
    lossless: bool
    max_height: int
    pixel_format: str


class Segment:
    def __init__(self, cfg: Settings, folder: Path) -> None:
        folder.mkdir()
        self.output = folder / "segment.mkv"
        self.video = folder / "video.mkv"
        self.errors = folder / "ffmpeg.log"
        self.video_started: float | None = None
        self.audio = (Audio(folder, cfg.system, cfg.mic)
                      if cfg.system or cfg.mic else None)
        
        if cfg.lossless:
            quality = ["-preset", "ultrafast", "-crf", "0"]
            encoder = "libx264"
            pixel_format = "gbrp"  # True RGB, zero color loss
        elif cfg.high_quality:
            quality = ["-preset", "slow", "-crf", "14"]
            encoder = "libx264"
            pixel_format = cfg.pixel_format  # Ideally yuv444p for sharp text
        else:
            encoder = cfg.encoder
            quality = HARDWARE_QUALITY.get(encoder, SOFTWARE_QUALITY)
            pixel_format = cfg.pixel_format
            
        filters = video_filter(
            cfg.brightness, cfg.contrast, 
            pixel_format, cfg.max_height, cfg.area.h
        )
        
        command = [
            ffmpeg_path(), "-hide_banner", "-loglevel", "error", "-y",
            "-progress", "pipe:1", "-stats_period", "0.1", "-nostats",
            *source_args(cfg.area, cfg.fps, cfg.use_dda), "-vf", filters,
            "-c:v", encoder, *quality, "-g", str(cfg.fps * 2), *COLOR_PROFILE,
            str(self.video),
        ]
        with self.errors.open("w") as log:
            self.process = subprocess.Popen(
                command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                stderr=log, text=True, creationflags=NO_WINDOW)
        threading.Thread(target=self._watch, daemon=True).start()

    def _watch(self) -> None:
        for line in self.process.stdout:
            key, _, value = line.strip().partition("=")
            if (key == "out_time_us" and self.video_started is None
                    and value.isdigit() and int(value) > 0):
                self.video_started = time.monotonic() - int(value) / 1_000_000

    def stop(self) -> Path:
        if self.process.poll() is None:
            self.process.stdin.write("q")
            self.process.stdin.close()
        self.process.wait(timeout=60)
        if self.audio:
            self.audio.close()
        if not self.video.exists() or self.video.stat().st_size == 0:
            raise RuntimeError(f"Recording failed:\n{self.errors.read_text()[-1500:]}")
        tracks = self.audio.tracks if self.audio else []
        if not tracks:
            return self.video
        args = ["-i", str(self.video)]
        for track in tracks:
            lead = max((self.video_started or track.started) - track.started, 0)
            args += ["-ss", f"{lead:.3f}", "-i", str(track.path)]
        inputs = "".join(f"[{i}:a]" for i in range(1, len(tracks) + 1))
        mix = f"{inputs}amix=inputs={len(tracks)}:duration=longest:normalize=0[a]"
        result = run_ffmpeg([
            *args, "-filter_complex", mix, "-map", "0:v", "-map", "[a]",
            "-c:v", "copy", "-c:a", "aac", "-b:a", "192k", "-ar", "48000",
            "-shortest", str(self.output)])
        if result.returncode:
            raise RuntimeError(f"Audio merge failed:\n{result.stderr[-1500:]}")
        return self.output


def join(parts: list[Path], folder: Path) -> Path:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    target = OUT_DIR / f"rec_{time.strftime('%Y%m%d_%H%M%S')}.mkv"
    listing = folder / "parts.txt"
    listing.write_text("".join(f"file '{p.as_posix()}'\n" for p in parts))
    result = run_ffmpeg(["-f", "concat", "-safe", "0", "-i", str(listing),
                         "-c", "copy", str(target)])
    if result.returncode:
        raise RuntimeError(f"Join failed. Parts kept in {folder}\n{result.stderr}")
    shutil.rmtree(folder, ignore_errors=True)
    return target


def youtube_copy(source: Path) -> Path:
    target = source.with_name(f"{source.stem}_youtube.mp4")
    result = run_ffmpeg([
        "-i", str(source), "-vf", "scale=iw*2:ih*2:flags=neighbor,format=yuv420p",
        "-c:v", "libx264", *SOFTWARE_QUALITY, *COLOR_PROFILE, "-c:a", "aac",
        "-b:a", "192k", str(target)])
    if result.returncode:
        raise RuntimeError(result.stderr[-1500:])
    return target


def copy_image(path: Path) -> None:
    quoted = str(path).replace("'", "''")
    subprocess.run(
        ["powershell", "-NoProfile", "-STA", "-Command",
         "Add-Type -A System.Windows.Forms,System.Drawing;"
         f"$i=[Drawing.Image]::FromFile('{quoted}');"
         "[Windows.Forms.Clipboard]::SetImage($i);$i.Dispose()"],
        creationflags=NO_WINDOW, check=False)


def compress(source: Path, level: str) -> Path:
    crf, fps_cap, audio_rate = SIZE_LEVELS[level]
    target = source.with_name(f"{source.stem}_{level.lower()}.mp4")
    preset = "6" if (os.cpu_count() or 1) >= 8 else "8"
    codecs = (
        ["-c:v", "libsvtav1", "-preset", preset, "-crf", str(crf),
         "-svtav1-params", "scm=1"],
        ["-c:v", "libx265", "-preset", "medium", "-crf", str(crf - 12),
         "-tag:v", "hvc1"],
    )
    rate = ["-vf", f"fps={fps_cap}"] if fps_cap else []
    for codec in codecs:
        result = run_ffmpeg([
            "-i", str(source), *rate, *codec, "-pix_fmt", "yuv420p", "-g", "300",
            "-c:a", "libopus", "-b:a", audio_rate, "-ac", "1", str(target)])
        if result.returncode == 0:
            return target
    raise RuntimeError(result.stderr[-1500:])


def window_areas() -> dict[str, Area]:
    user32, dwm = ctypes.windll.user32, ctypes.windll.dwmapi
    found: dict[str, Area] = {}

    @ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    def visit(hwnd: int, _: int) -> bool:
        length = user32.GetWindowTextLengthW(hwnd)
        if length and user32.IsWindowVisible(hwnd) and not user32.IsIconic(hwnd):
            title = ctypes.create_unicode_buffer(length + 1)
            user32.GetWindowTextW(hwnd, title, length + 1)
            r = wintypes.RECT()
            dwm.DwmGetWindowAttribute(hwnd, 9, ctypes.byref(r), ctypes.sizeof(r))
            if r.right - r.left >= 64 and r.bottom - r.top >= 64:
                found[title.value] = Area(
                    r.left, r.top, r.right - r.left, r.bottom - r.top)
        return True

    user32.EnumWindows(visit, 0)
    return found


class Bar(tk.Toplevel):
    def __init__(self, app: "App") -> None:
        super().__init__(app.root, bg="#202020")
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self._drag_data = {"x": 0, "y": 0}

        style = {"bg": "#202020", "fg": "white", "font": ("Segoe UI", 11, "bold")}
        button_style = {**style, "bd": 0, "activebackground": "#404040", "padx": 10, "relief": "flat"}
        
        self.dot = tk.Label(self, text="●", **{**style, "fg": "#ff3b30"})
        self.clock = tk.Label(self, text="00:00", width=7, **style)
        self.pause = tk.Button(self, text="⏸ Pause", width=9, command=app.toggle_pause, **button_style)
        stop = tk.Button(self, text="■ Stop", command=app.stop, **button_style)
        
        widgets = [self.dot, self.clock, self.pause, stop]
        for widget in widgets:
            widget.pack(side="left", padx=6, pady=8)
            widget.bind("<ButtonPress-1>", self._start_drag)
            widget.bind("<B1-Motion>", self._on_drag)
            
        self.update_idletasks()
        x = (self.winfo_screenwidth() - self.winfo_reqwidth()) // 2
        self.geometry(f"+{x}+8")
        hwnd = ctypes.windll.user32.GetAncestor(self.winfo_id(), 2)
        ctypes.windll.user32.SetWindowDisplayAffinity(hwnd, 0x11)

    def _start_drag(self, event):
        self._drag_data["x"] = event.x
        self._drag_data["y"] = event.y

    def _on_drag(self, event):
        x = self.winfo_pointerx() - self._drag_data["x"]
        y = self.winfo_pointery() - self._drag_data["y"]
        self.geometry(f"+{x}+{y}")


class App:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.screen = (root.winfo_screenwidth(), root.winfo_screenheight())
        self.encoder = pick_encoder()
        self.auto_fps, self.max_height = auto_profile(self.encoder, *self.screen)
        self.use_dda = ddagrab_works()
        self.cfg: Settings | None = None
        self.segment: Segment | None = None
        self.bar: Bar | None = None
        self.folder = Path()
        self.parts: list[Path] = []
        self.elapsed = 0.0
        self.resumed = 0.0
        self.busy = self.selecting = False
        self.windows: dict[str, Area] = {}
        self.events: queue.Queue[Callable[[], None]] = queue.Queue()

        self.status = tk.StringVar(value=f"Ready | Encoder: {self.encoder} | Auto: {self.auto_fps} FPS")
        self._build()
        threading.Thread(target=self._hotkeys, daemon=True).start()
        root.protocol("WM_DELETE_WINDOW", self.close)
        self._poll()

    def _build(self) -> None:
        self.root.title("Pro Screen Recorder")
        self.root.resizable(False, False)
        
        style = ttk.Style()
        style.theme_use("clam")
        
        main_frame = ttk.Frame(self.root, padding=15)
        main_frame.grid(row=0, column=0, sticky="nsew")

        top_frame = ttk.Frame(main_frame)
        top_frame.grid(row=0, column=0, columnspan=2, sticky="ew", pady=(0, 15))
        
        ttk.Button(top_frame, text="● Record", command=self.record).pack(side="left", padx=2, fill="x", expand=True)
        ttk.Button(top_frame, text="✂ Snip", command=self.screenshot).pack(side="left", padx=2, fill="x", expand=True)
        ttk.Button(top_frame, text="Compress", command=lambda: self.convert(lambda p: compress(p, self.size.get()))).pack(side="left", padx=2, fill="x", expand=True)
        ttk.Button(top_frame, text="YouTube", command=lambda: self.convert(youtube_copy)).pack(side="left", padx=2, fill="x", expand=True)

        def add_combo(parent, row, label, var, values):
            ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w", pady=4)
            box = ttk.Combobox(parent, textvariable=var, values=values, state="readonly", width=25)
            box.grid(row=row, column=1, sticky="ew", pady=4)
            return box

        capture_frame = ttk.LabelFrame(main_frame, text="Capture Settings", padding=10)
        capture_frame.grid(row=1, column=0, columnspan=2, sticky="ew", pady=5)
        
        self.mode = tk.StringVar(value="Full screen")
        self.window = tk.StringVar()
        self.fps = tk.StringVar(value="60") # Default to 60 for smoother recording
        
        add_combo(capture_frame, 0, "Source:", self.mode, ["Full screen", "Region", "Window"])
        win_combo = add_combo(capture_frame, 1, "Window:", self.window, [])
        win_combo["postcommand"] = lambda: (setattr(self, 'windows', window_areas()), win_combo.config(values=list(self.windows)))
        add_combo(capture_frame, 2, "Frame Rate:", self.fps, ["Auto", "30", "60", "120"])

        quality_frame = ttk.LabelFrame(main_frame, text="Quality & Encoding", padding=10)
        quality_frame.grid(row=2, column=0, columnspan=2, sticky="ew", pady=5)
        
        self.quality = tk.StringVar(value="Sharp Text (CPU)") # Default to sharp text to prevent bleeding
        self.pixel_format = tk.StringVar(value="yuv444p (No Color Loss)")
        self.size = tk.StringVar(value="Small")
        
        add_combo(quality_frame, 0, "Preset:", self.quality, ["High Quality (GPU)", "Sharp Text (CPU)", "Lossless (CPU)"])
        add_combo(quality_frame, 1, "Color Format:", self.pixel_format, ["yuv420p (Standard)", "yuv444p (No Color Loss)"])
        add_combo(quality_frame, 2, "Compress Size:", self.size, list(SIZE_LEVELS))
        
        ttk.Label(quality_frame, text="💡 Tip: 'Sharp Text (CPU)' + 'yuv444p' ব্যবহার করুন কালার ব্লিডিং সম্পূর্ণ বন্ধ করতে।", 
                  foreground="#4CAF50", font=("Segoe UI", 9)).grid(row=3, column=0, columnspan=2, sticky="w", pady=(5,0))

        audio_frame = ttk.LabelFrame(main_frame, text="Audio Settings", padding=10)
        audio_frame.grid(row=3, column=0, columnspan=2, sticky="ew", pady=5)
        
        self.system = tk.BooleanVar(value=True if pyaudio else False)
        self.mic = tk.BooleanVar(value=False)
        
        sys_chk = ttk.Checkbutton(audio_frame, text="System Sound (Loopback)", variable=self.system)
        mic_chk = ttk.Checkbutton(audio_frame, text="Microphone", variable=self.mic)
        
        if not pyaudio:
            sys_chk.configure(state="disabled")
            mic_chk.configure(state="disabled")
            
        sys_chk.pack(side="left", padx=(0, 20))
        mic_chk.pack(side="left")

        adj_frame = ttk.LabelFrame(main_frame, text="Video Adjustments", padding=10)
        adj_frame.grid(row=4, column=0, columnspan=2, sticky="ew", pady=5)
        
        self.brightness = tk.IntVar(value=0)
        self.contrast = tk.IntVar(value=0)
        
        ttk.Label(adj_frame, text="Brightness").grid(row=0, column=0, sticky="w")
        ttk.Scale(adj_frame, from_=-50, to=50, orient="horizontal", variable=self.brightness).grid(row=0, column=1, sticky="ew", padx=5)
        
        ttk.Label(adj_frame, text="Contrast").grid(row=1, column=0, sticky="w")
        ttk.Scale(adj_frame, from_=-50, to=50, orient="horizontal", variable=self.contrast).grid(row=1, column=1, sticky="ew", padx=5)

        ttk.Label(main_frame, textvariable=self.status, wraplength=400, foreground="gray").grid(
            row=5, column=0, columnspan=2, sticky="w", pady=(15, 0))

    def _with_area(self, then: Callable[[Area], None]) -> None:
        try:
            if self.mode.get() == "Region":
                self._select_region(then)
                return
            area = Area(0, 0, *self.screen)
            if self.mode.get() == "Window":
                area = window_areas().get(self.window.get())
                if not area:
                    raise ValueError("Select an open window first.")
            then(area.clipped(*self.screen))
        except ValueError as error:
            self.root.deiconify()
            messagebox.showerror("Screen Recorder", str(error))

    def _select_region(self, then: Callable[[Area], None]) -> None:
        self.selecting = True
        self.root.withdraw()
        overlay = tk.Toplevel(self.root)
        overlay.overrideredirect(True)
        overlay.geometry(f"{self.screen[0]}x{self.screen[1]}+0+0")
        overlay.attributes("-alpha", 0.35, "-topmost", True)
        canvas = tk.Canvas(overlay, cursor="crosshair", bg="black", highlightthickness=0)
        canvas.pack(fill="both", expand=True)
        canvas.create_text(self.screen[0] // 2, 30, fill="white", text="Drag to select an area (Esc to cancel)")
        start = [0, 0]

        def press(e: tk.Event) -> None:
            start[:] = e.x, e.y
            canvas.create_rectangle(e.x, e.y, e.x, e.y, outline="white", width=2, tags="box")

        def finish(area: Area | None) -> None:
            overlay.destroy()
            self.root.update()
            self.selecting = False
            if area is None:
                self.root.deiconify()
                return
            try:
                then(area.clipped(*self.screen))
            except ValueError as error:
                self.root.deiconify()
                messagebox.showerror("Screen Recorder", str(error))

        canvas.bind("<ButtonPress-1>", press)
        canvas.bind("<B1-Motion>", lambda e: canvas.coords("box", *start, e.x, e.y))
        canvas.bind("<ButtonRelease-1>", lambda e: finish(Area(
            min(start[0], e.x), min(start[1], e.y), abs(e.x - start[0]), abs(e.y - start[1]))))
        overlay.bind("<Escape>", lambda _: finish(None))
        overlay.focus_force()

    def record(self) -> None:
        if not (self.busy or self.selecting or self.cfg):
            self._with_area(self._begin)

    def _begin(self, area: Area) -> None:
        chosen = self.fps.get()
        quality_val = self.quality.get()
        high_quality = quality_val.startswith("Sharp")
        lossless = quality_val.startswith("Lossless")
        pixel_format = "yuv444p" if self.pixel_format.get().startswith("yuv444p") else "yuv420p"
        
        self.cfg = Settings(
            area, 
            self.auto_fps if chosen == "Auto" else int(chosen), 
            self.encoder, 
            self.use_dda,
            self.brightness.get(), 
            self.contrast.get(), 
            self.system.get(),
            self.mic.get(), 
            high_quality,
            lossless,
            self.max_height if chosen == "Auto" else area.h,
            pixel_format
        )
        self.folder = Path(tempfile.mkdtemp(prefix="rec_"))
        self.parts, self.elapsed = [], 0.0
        self.root.withdraw()
        self.bar = Bar(self)
        self._start_segment()

    def _start_segment(self) -> None:
        try:
            self.segment = Segment(self.cfg, self.folder / str(len(self.parts)))
        except (OSError, LookupError) as error:
            messagebox.showerror("Cannot record", str(error))
            self.stop()
            return
        self.resumed = time.monotonic()
        self.bar.pause["text"] = "⏸ Pause"

    def _end_segment(self, then: Callable[[], None]) -> None:
        segment, self.segment = self.segment, None
        self.elapsed += time.monotonic() - self.resumed
        self._background("Saving…", segment.stop, lambda path: (self.parts.append(path), then()), then)

    def toggle_pause(self) -> None:
        if not self.cfg or self.busy:
            return
        if self.segment:
            self.bar.pause["text"] = "▶ Resume"
            self._end_segment(lambda: None)
        else:
            self._start_segment()

    def stop(self) -> None:
        if not self.cfg or self.busy:
            return
        if self.segment:
            self._end_segment(self._finish)
        else:
            self._finish()

    def _finish(self) -> None:
        self.cfg = None
        self.bar.destroy()
        self.root.deiconify()
        if not self.parts:
            return
        parts, folder = list(self.parts), self.folder
        self._background("Joining…", lambda: join(parts, folder), lambda path: self.status.set(f"Saved: {path}"))

    def toggle(self) -> None:
        self.stop() if self.cfg else self.record()

    def _background(self, message: str, job: Callable[[], Path],
                    success: Callable[[Path], object], failure: Callable[[], None] = lambda: None) -> None:
        self.busy = True
        self.status.set(message)

        def done(path: Path | None, error: str) -> None:
            self.busy = False
            if path:
                success(path)
            else:
                self.root.deiconify()
                messagebox.showerror("Screen Recorder", error)
                failure()

        def work() -> None:
            try:
                path, text = job(), ""
            except (RuntimeError, OSError, subprocess.TimeoutExpired) as error:
                path, text = None, str(error)
            self.events.put(lambda: done(path, text))

        threading.Thread(target=work).start()

    def screenshot(self) -> None:
        if not (self.busy or self.selecting):
            self._with_area(self._capture)

    def _capture(self, area: Area) -> None:
        self.root.withdraw()
        self.root.update()
        time.sleep(0.3)
        OUT_DIR.mkdir(parents=True, exist_ok=True)
        path = OUT_DIR / f"shot_{time.strftime('%Y%m%d_%H%M%S')}.png"
        
        # FORCE RGB24: This guarantees 100% pixel-perfect color accuracy for screenshots
        # bypassing any YUV chroma subsampling that causes color bleeding.
        result = run_ffmpeg([
            *source_args(area, 30, self.use_dda), 
            "-pix_fmt", "rgb24", 
            "-frames:v", "1", 
            str(path)
        ])
        
        if result.returncode:
            self.status.set(result.stderr[-300:])
        else:
            copy_image(path)
            self.status.set(f"Saved and copied: {path}")
        if not self.cfg:
            self.root.deiconify()

    def convert(self, job: Callable[[Path], Path]) -> None:
        if self.busy or self.cfg:
            return
        name = filedialog.askopenfilename(initialdir=OUT_DIR, filetypes=[("Video", "*.mkv *.mp4")])
        if name:
            self._background("Converting… this can take a while", lambda: job(Path(name)), lambda path: self.status.set(f"Saved: {path}"))

    def _hotkeys(self) -> None:
        user32 = ctypes.windll.user32
        actions = {"R": self.toggle, "P": self.toggle_pause, "S": self.screenshot}
        ctrl_alt_norepeat = 0x0002 | 0x0001 | 0x4000
        for key in actions:
            if not user32.RegisterHotKey(None, ord(key), ctrl_alt_norepeat, ord(key)):
                self.events.put(lambda k=key: self.status.set(f"Ctrl+Alt+{k} is used by another app"))
        message = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
            if message.message == 0x0312:
                self.events.put(actions[chr(message.wParam)])

    def _poll(self) -> None:
        while not self.events.empty():
            self.events.get()()
        if self.cfg:
            running = self.segment is not None
            total = self.elapsed + (time.monotonic() - self.resumed if running else 0)
            self.bar.clock["text"] = "{:02}:{:02}".format(*divmod(int(total), 60))
            blink = running and int(time.monotonic() * 2) % 2
            self.bar.dot["fg"] = "#202020" if blink else ("#ff3b30" if running else "#ffcc00")
            if running and self.segment.process.poll() is not None:
                self.stop()
        self.root.after(100, self._poll)

    def close(self) -> None:
        if self.cfg:
            self.stop()
        if self.busy or self.cfg:
            self.root.after(500, self.close)
        else:
            self.root.destroy()


def main() -> int:
    ctypes.windll.shcore.SetProcessDpiAwareness(2)
    root = tk.Tk()
    try:
        App(root)
    except FileNotFoundError as error:
        messagebox.showerror("Screen Recorder", str(error))
        return 1
    root.mainloop()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
