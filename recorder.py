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


BG, CARD, LINE = "#101218", "#1b1e27", "#2c313f"
TEXT, MUTED = "#f5f5f7", "#98a0b3"
RED, BLUE, AMBER, GREEN = "#ff453a", "#0a84ff", "#ffc14d", "#30d158"
SCALE = 1.0  # set from the monitor DPI at startup


def px(value: float) -> int:
    return round(value * SCALE)


def rounded(canvas: tk.Canvas, x1: int, y1: int, x2: int, y2: int, r: int,
            fill: str, outline: str = "", tags: str = "") -> int:
    r = max(0, min(r, (x2 - x1) // 2, (y2 - y1) // 2))
    points = (x1 + r, y1, x1 + r, y1, x2 - r, y1, x2 - r, y1, x2, y1, x2, y1 + r,
              x2, y1 + r, x2, y2 - r, x2, y2 - r, x2, y2, x2 - r, y2, x2 - r, y2,
              x1 + r, y2, x1 + r, y2, x1, y2, x1, y2 - r, x1, y2 - r, x1, y1 + r,
              x1, y1 + r, x1, y1)
    return canvas.create_polygon(points, smooth=True, fill=fill,
                                 outline=outline, tags=tags)


class Control(tk.Canvas):
    def __init__(self, parent: tk.Widget, width: int, height: int) -> None:
        super().__init__(parent, width=px(width), height=px(height), bg=parent["bg"],
                         highlightthickness=0, cursor="hand2", takefocus=1)
        self.w, self.h = px(width), px(height)
        self.bind("<FocusIn>", lambda _: self.draw())
        self.bind("<FocusOut>", lambda _: self.draw())

    def ring(self) -> str:
        return TEXT if self.focus_displayof() == self else ""

    def draw(self) -> None:
        raise NotImplementedError


class PillButton(Control):
    def __init__(self, parent: tk.Widget, text: str, command: Callable[[], object],
                 color: str = LINE, width: int = 150, height: int = 42) -> None:
        super().__init__(parent, width, height)
        self.text, self.command, self.color, self.hover = text, command, color, False
        for event in ("<ButtonRelease-1>", "<Return>", "<space>"):
            self.bind(event, lambda _: self.command())
        self.bind("<Enter>", lambda _: self._hover(True))
        self.bind("<Leave>", lambda _: self._hover(False))
        self.draw()

    def _hover(self, value: bool) -> None:
        self.hover = value
        self.draw()

    def __setitem__(self, key: str, value: str) -> None:
        if key == "text":
            self.text = value
            self.draw()
        else:
            super().__setitem__(key, value)

    def draw(self) -> None:
        self.delete("all")
        rounded(self, 1, 1, self.w - 1, self.h - 1, self.h // 2, self.color,
                TEXT if self.hover else self.ring())
        self.create_text(self.w // 2, self.h // 2, text=self.text, fill="white",
                         font=("Segoe UI Semibold", 10))


class Segmented(Control):
    """Capsule picker with a gliding highlight."""

    def __init__(self, parent: tk.Widget, variable: tk.StringVar,
                 options: dict[str, str], width: int = 300) -> None:
        super().__init__(parent, width, 36)
        self.variable, self.values = variable, list(options)
        self.labels = list(options.values())
        self.step = (self.w - px(8)) / len(self.values)
        self.position = float(self.values.index(variable.get()))
        self.job: str | None = None
        self.bind("<ButtonRelease-1>", lambda e: self._pick(int((e.x - px(4)) // self.step)))
        self.bind("<Left>", lambda _: self._pick(self._index() - 1))
        self.bind("<Right>", lambda _: self._pick(self._index() + 1))
        variable.trace_add("write", lambda *_: self._glide())
        self.draw()

    def _index(self) -> int:
        return self.values.index(self.variable.get())

    def _pick(self, index: int) -> None:
        self.focus_set()
        self.variable.set(self.values[max(0, min(index, len(self.values) - 1))])

    def _glide(self) -> None:
        if self.job:
            self.after_cancel(self.job)
        gap = self._index() - self.position
        self.position += gap * 0.3
        if abs(gap) < 0.02:
            self.position = float(self._index())
        self.job = (self.after(15, self._glide)
                    if self.position != self._index() else None)
        self.draw()

    def draw(self) -> None:
        self.delete("all")
        rounded(self, 0, 0, self.w - 1, self.h - 1, self.h // 2, BG, self.ring() or LINE)
        left = px(4) + round(self.position * self.step)
        rounded(self, left, px(4), left + round(self.step), self.h - px(4), self.h // 2, "#474e63")
        for i, label in enumerate(self.labels):
            self.create_text(px(4) + round((i + 0.5) * self.step), self.h // 2, text=label,
                             fill=TEXT if i == self._index() else MUTED,
                             font=("Segoe UI Semibold", 9))


class Switch(Control):
    def __init__(self, parent: tk.Widget, variable: tk.BooleanVar, enabled: bool = True) -> None:
        super().__init__(parent, 46, 26)
        self.variable, self.enabled = variable, enabled
        for event in ("<ButtonRelease-1>", "<space>"):
            self.bind(event, lambda _: self._flip())
        self.draw()

    def _flip(self) -> None:
        if self.enabled:
            self.variable.set(not self.variable.get())
            self.draw()

    def draw(self) -> None:
        self.delete("all")
        on = self.variable.get()
        rounded(self, 0, 0, self.w - 1, self.h - 1, self.h // 2,
                GREEN if on else LINE, self.ring())
        x = self.w - self.h + px(3) if on else px(3)
        self.create_oval(x, px(3), x + self.h - px(6), self.h - px(3), fill=TEXT, outline="")


class Slider(Control):
    def __init__(self, parent: tk.Widget, variable: tk.IntVar) -> None:
        super().__init__(parent, 220, 28)
        self.variable = variable
        self.bind("<ButtonPress-1>", self._drag)
        self.bind("<B1-Motion>", self._drag)
        self.bind("<Double-Button-1>", lambda _: self._set(0))
        self.bind("<Left>", lambda _: self._set(variable.get() - 1))
        self.bind("<Right>", lambda _: self._set(variable.get() + 1))
        self.draw()

    def _drag(self, event: tk.Event) -> None:
        self.focus_set()
        self._set(round((event.x - px(8)) / (self.w - px(52)) * 100 - 50))

    def _set(self, value: int) -> None:
        self.variable.set(max(-50, min(value, 50)))
        self.draw()

    def draw(self) -> None:
        self.delete("all")
        value, mid, end = self.variable.get(), self.h // 2, self.w - px(44)
        x = px(8) + round((value + 50) / 100 * (end - px(8)))
        rounded(self, px(8), mid - px(3), end, mid + px(3), px(3), LINE)
        self.create_line((px(8) + end) // 2, mid, x, mid, fill=BLUE, width=px(6))
        self.create_oval(x - px(8), mid - px(8), x + px(8), mid + px(8),
                         fill=TEXT, outline=self.ring())
        self.create_text(self.w, mid, text=f"{value:+d}" if value else "0",
                         anchor="e", fill=MUTED, font=("Segoe UI", 9))


class Card(tk.Canvas):
    """Rounded panel; put widgets in .body."""

    def __init__(self, parent: tk.Widget, title: str) -> None:
        super().__init__(parent, bg=parent["bg"], highlightthickness=0)
        self.body = tk.Frame(self, bg=CARD)
        self.body.columnconfigure(1, weight=1)
        tk.Label(self.body, text=title, bg=CARD, fg=TEXT, font=("Segoe UI Semibold", 12)).grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, px(6)))
        self.item = self.create_window(px(16), px(14), window=self.body, anchor="nw")
        self.body.update_idletasks()
        self.configure(width=self.body.winfo_reqwidth() + px(32),
                       height=self.body.winfo_reqheight() + px(28))
        self.bind("<Configure>", self._paint)

    def fit(self) -> None:
        self.body.update_idletasks()
        self.configure(width=self.body.winfo_reqwidth() + px(32),
                       height=self.body.winfo_reqheight() + px(28))

    def _paint(self, event: tk.Event) -> None:
        self.delete("panel")
        rounded(self, 1, 1, event.width - 2, event.height - 2, px(18), CARD, LINE, "panel")
        self.itemconfigure(self.item, width=event.width - px(32))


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
    """Floating timer and controls: draggable and hidden from the capture."""

    def __init__(self, app: "App") -> None:
        super().__init__(app.root, bg=CARD, cursor="fleur")
        self.app = app
        self.overrideredirect(True)
        self.attributes("-topmost", True)
        self._offset: tuple[int, int] | None = None

        body = tk.Frame(self, bg=CARD, padx=px(20), pady=px(10))
        body.pack()
        self.dot = tk.Canvas(body, width=px(14), height=px(14), bg=CARD, highlightthickness=0)
        self.light = self.dot.create_oval(1, 1, px(12), px(12), fill=RED, outline="")
        self.dot.pack(side="left")
        times = tk.Frame(body, bg=CARD)
        times.pack(side="left", padx=px(10))
        self.clock = tk.Label(times, text="00:00:00", width=8, anchor="w", bg=CARD,
                              fg=TEXT, font=("Segoe UI Semibold", 18))
        self.clock.pack(anchor="w")
        self.state_text = tk.Label(times, text="Recording", bg=CARD, fg=RED,
                                   font=("Segoe UI Semibold", 9))
        self.state_text.pack(anchor="w")

        info = tk.Frame(body, bg=CARD)
        info.pack(side="left", padx=(px(6), px(16)))
        cfg = app.cfg
        sound = " and ".join(n for n, on in (("System", cfg.system), ("Mic", cfg.mic)) if on)
        self.size_text = tk.Label(info, text="0.0 MB", bg=CARD, fg=TEXT,
                                  font=("Segoe UI Semibold", 10))
        self.size_text.pack(anchor="w")
        for line in (f"{cfg.area.w}×{cfg.area.h} at {cfg.fps} fps",
                     f"Audio: {sound or 'Off'}"):
            tk.Label(info, text=line, bg=CARD, fg=MUTED, font=("Segoe UI", 8)).pack(anchor="w")

        self.pause = PillButton(body, "⏸ Pause", app.toggle_pause, width=100, height=38)
        self.pause.pack(side="left", padx=px(4))
        PillButton(body, "■ Stop", app.stop, RED, width=86, height=38).pack(side="left")

        self.bind("<ButtonPress-1>", self._start_drag)
        self.bind("<B1-Motion>", self._on_drag)
        self.bind("<ButtonRelease-1>", self._end_drag)

        self.update_idletasks()
        width, height = self.winfo_reqwidth(), self.winfo_reqheight()
        default = ((self.winfo_screenwidth() - width) // 2, px(12))
        x, y = app.bar_position or default
        self.geometry(f"+{x}+{y}")
        user32 = ctypes.windll.user32
        hwnd = user32.GetAncestor(self.winfo_id(), 2)
        region = ctypes.windll.gdi32.CreateRoundRectRgn(
            0, 0, width + 1, height + 1, height, height)
        user32.SetWindowRgn(hwnd, region, True)
        # 0x11 = WDA_EXCLUDEFROMCAPTURE (Windows 10 version 2004 or newer)
        if not user32.SetWindowDisplayAffinity(hwnd, 0x11):
            self.size_text["fg"] = AMBER
            tk.Label(info, text="Bar is visible in video", bg=CARD, fg=AMBER).pack()

    def refresh(self, seconds: int, running: bool, size: int) -> None:
        minutes, sec = divmod(seconds, 60)
        hours, minutes = divmod(minutes, 60)
        self.clock["text"] = f"{hours:02}:{minutes:02}:{sec:02}"
        color = RED if running else AMBER
        self.state_text.configure(text="Recording" if running else "Paused", fg=color)
        blink = running and int(time.monotonic() * 2) % 2
        self.dot.itemconfigure(self.light, fill=CARD if blink else color)
        self.size_text["text"] = f"{size / 1_048_576:.1f} MB"

    def _start_drag(self, event: tk.Event) -> None:
        if not isinstance(event.widget, PillButton):
            self._offset = (event.x_root - self.winfo_x(), event.y_root - self.winfo_y())

    def _on_drag(self, event: tk.Event) -> None:
        if self._offset:
            x, y = event.x_root - self._offset[0], event.y_root - self._offset[1]
            self.app.bar_position = (x, y)
            self.geometry(f"+{x}+{y}")

    def _end_drag(self, _: tk.Event) -> None:
        self._offset = None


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
        self.bar_position: tuple[int, int] | None = None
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

    def _theme(self) -> None:
        global SCALE
        SCALE = self.root.winfo_fpixels("1i") / 96
        self.root.configure(bg=BG)
        style = ttk.Style()
        style.theme_use("clam")
        style.configure("TCombobox", fieldbackground=BG, background=LINE, foreground=TEXT,
                        arrowcolor=TEXT, bordercolor=LINE, lightcolor=BG, darkcolor=BG,
                        padding=px(5))
        style.map("TCombobox", fieldbackground=[("readonly", BG)],
                  foreground=[("readonly", TEXT)], selectbackground=[("readonly", BG)],
                  selectforeground=[("readonly", TEXT)])
        for option, value in (("background", CARD), ("foreground", TEXT),
                              ("selectBackground", BLUE)):
            self.root.option_add(f"*TCombobox*Listbox.{option}", value)

    def _label(self, card: Card, row: int, text: str) -> None:
        tk.Label(card.body, text=text, bg=CARD, fg=MUTED, font=("Segoe UI", 10)).grid(
            row=row, column=0, sticky="w", pady=px(5), padx=(0, px(14)))

    def _build(self) -> None:
        self.root.title("Pro Screen Recorder")
        self.root.resizable(False, False)
        self._theme()

        main = tk.Frame(self.root, bg=BG, padx=px(16), pady=px(14))
        main.grid(sticky="nsew")

        header = tk.Frame(main, bg=BG)
        header.grid(row=0, column=0, columnspan=2, sticky="ew", padx=px(6))
        tk.Label(header, text="Pro Screen Recorder", bg=BG, fg=TEXT,
                 font=("Segoe UI Semibold", 18)).pack(side="left")
        summary = tk.Label(header, bg=BG, fg=MUTED, font=("Segoe UI", 9), justify="right")
        summary.pack(side="right", padx=(px(20), 0))

        actions = tk.Frame(main, bg=BG)
        actions.grid(row=1, column=0, columnspan=2, pady=px(12))
        for text, command, color in (
            ("● Start recording", self.record, RED),
            ("✂ Screenshot", self.screenshot, BLUE),
            ("Compress video", lambda: self.convert(lambda p: compress(p, self.size.get())), LINE),
            ("YouTube copy", lambda: self.convert(youtube_copy), LINE),
        ):
            PillButton(actions, text, command, color, width=168).pack(side="left", padx=px(5))

        self.mode = tk.StringVar(value="Full screen")
        self.window = tk.StringVar()
        self.fps = tk.StringVar(value="60")
        self.quality = tk.StringVar(value="Sharp Text (CPU)")
        self.pixel_format = tk.StringVar(value="yuv444p (No Color Loss)")
        self.size = tk.StringVar(value="Small")
        self.system = tk.BooleanVar(value=bool(pyaudio))
        self.mic = tk.BooleanVar(value=False)
        self.brightness = tk.IntVar(value=0)
        self.contrast = tk.IntVar(value=0)

        def same(*names: str) -> dict[str, str]:
            return {n: n for n in names}

        capture = Card(main, "Capture")
        pickers = (
            ("Source", self.mode, same("Full screen", "Region", "Window")),
            ("Frame rate", self.fps, same("Auto", "30", "60", "120")))
        for row, (text, variable, options) in zip((1, 3), pickers):
            self._label(capture, row, text)
            Segmented(capture.body, variable, options, 250).grid(row=row, column=1, sticky="e")
        self._label(capture, 2, "Window")
        combo = ttk.Combobox(capture.body, textvariable=self.window, state="readonly", width=28)
        combo.grid(row=2, column=1, sticky="ew")
        combo["postcommand"] = lambda: (
            setattr(self, "windows", window_areas()),
            combo.config(values=list(self.windows)))

        quality = Card(main, "Quality")
        for row, (text, variable, options) in enumerate((
            ("Preset", self.quality, {"High Quality (GPU)": "GPU",
                                      "Sharp Text (CPU)": "Sharp text",
                                      "Lossless (CPU)": "Lossless"}),
            ("Color", self.pixel_format, {"yuv420p (Standard)": "Standard 4:2:0",
                                          "yuv444p (No Color Loss)": "Full 4:4:4"}),
            ("Compress to", self.size, same(*SIZE_LEVELS))), start=1):
            self._label(quality, row, text)
            Segmented(quality.body, variable, options, 250).grid(row=row, column=1, sticky="e")

        audio = Card(main, "Audio")
        for row, (text, variable) in enumerate(
                (("System sound", self.system), ("Microphone", self.mic)), start=1):
            self._label(audio, row, text)
            Switch(audio.body, variable, bool(pyaudio)).grid(row=row, column=1, sticky="e", pady=px(3))

        picture = Card(main, "Picture")
        for row, (text, variable) in enumerate(
                (("Brightness", self.brightness), ("Contrast", self.contrast)), start=1):
            self._label(picture, row, text)
            Slider(picture.body, variable).grid(row=row, column=1, sticky="e")

        for card, row, column in ((capture, 2, 0), (quality, 2, 1), (audio, 3, 0), (picture, 3, 1)):
            card.fit()
            card.grid(row=row, column=column, sticky="nsew", padx=px(5), pady=px(5))

        def summarize(*_: object) -> None:
            summary["text"] = (f"{self.mode.get()}, {self.fps.get()} fps, {self.quality.get()}\n"
                               "Ctrl+Alt+R record, P pause, S screenshot")

        for variable in (self.mode, self.fps, self.quality):
            variable.trace_add("write", summarize)
        summarize()

        tk.Label(main, textvariable=self.status, bg=BG, fg=MUTED, wraplength=px(680),
                 justify="left", font=("Segoe UI", 9)).grid(
            row=4, column=0, columnspan=2, sticky="w", padx=px(6), pady=(px(8), 0))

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
            small = path.with_suffix(".webp")
            packed = run_ffmpeg(["-i", str(path), "-c:v", "libwebp", "-lossless", "1",
                                 "-compression_level", "6", "-pix_fmt", "bgra", str(small)])
            if packed.returncode == 0 and small.stat().st_size < path.stat().st_size:
                path.unlink()
                path = small
            else:
                small.unlink(missing_ok=True)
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
            size = sum(f.stat().st_size for f in self.folder.rglob("*.mkv") if f.exists())
            self.bar.refresh(int(total), running, size)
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
