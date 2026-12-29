"""Lightweight Windows screen recorder and screenshot tool.

Needs: FFmpeg 6+ (winget install Gyan.FFmpeg), pip install pyaudiowpatch
Run:   python recorder.py
Keys:  Ctrl+Alt+R start/stop, Ctrl+Alt+S screenshot
"""

from __future__ import annotations

import ctypes
import queue
import shutil
import subprocess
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
    "h264_nvenc": ["-preset", "p5", "-rc", "vbr", "-cq", "19", "-b:v", "0"],
    "h264_qsv": ["-global_quality", "19"],
    "h264_amf": ["-rc", "cqp", "-qp_i", "19", "-qp_p", "19"],
}
SOFTWARE_QUALITY = ["-preset", "veryfast", "-crf", "18"]
BT709 = [
    "-colorspace", "bt709", "-color_primaries", "bt709",
    "-color_trc", "bt709", "-color_range", "tv",
]


@dataclass(frozen=True)
class Area:
    x: int
    y: int
    w: int
    h: int

    def clipped(self, width: int, height: int) -> Area:
        """Clip to the primary monitor and force even sides (needed for 4:2:0)."""
        x, y = max(self.x, 0), max(self.y, 0)
        w = (min(self.x + self.w, width) - x) // 2 * 2
        h = (min(self.y + self.h, height) - y) // 2 * 2
        if w < 64 or h < 64:
            raise ValueError("Selected area is too small or not on the main monitor.")
        return Area(x, y, w, h)


def ffmpeg_path() -> str:
    local = Path(__file__).with_name("ffmpeg.exe")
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


def video_filter(encoder: str, brightness: int, contrast: int) -> str:
    """brightness: -50..50 -> eq -0.25..0.25; contrast: -50..50 -> eq 0.5..1.5."""
    steps = ["scale=out_color_matrix=bt709:out_range=tv", "format=yuv420p"]
    if brightness or contrast:
        steps.append(f"eq=brightness={brightness / 200}:contrast={1 + contrast / 100}")
    if encoder != "libx264":
        steps.append("format=nv12")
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
        # WASAPI loopback sends no data during silence, which would break A/V sync.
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


class Recording:
    def __init__(self, area: Area, fps: int, encoder: str, use_dda: bool,
                 brightness: int, contrast: int, system: bool, mic: bool) -> None:
        OUT_DIR.mkdir(parents=True, exist_ok=True)
        self.output = OUT_DIR / f"rec_{time.strftime('%Y%m%d_%H%M%S')}.mkv"
        self.temp = Path(tempfile.mkdtemp(prefix="rec_"))
        self.video = self.temp / "video.mkv"
        self.log = (self.temp / "ffmpeg.log").open("w", encoding="utf-8")
        self.video_started: float | None = None
        self.audio = Audio(self.temp, system, mic) if system or mic else None
        quality = HARDWARE_QUALITY.get(encoder, SOFTWARE_QUALITY)
        command = [
            ffmpeg_path(), "-hide_banner", "-loglevel", "error", "-y",
            "-progress", "pipe:1", "-stats_period", "0.1", "-nostats",
            *source_args(area, fps, use_dda),
            "-vf", video_filter(encoder, brightness, contrast),
            "-c:v", encoder, *quality, "-g", str(fps * 2), *BT709, str(self.video),
        ]
        self.process = subprocess.Popen(
            command, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=self.log,
            text=True, creationflags=NO_WINDOW,
        )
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
        self.log.close()
        if not self.video.exists() or self.video.stat().st_size == 0:
            error = (self.temp / "ffmpeg.log").read_text(encoding="utf-8")
            raise RuntimeError(f"Recording failed:\n{error[-1500:]}")
        self._mux()
        shutil.rmtree(self.temp, ignore_errors=True)
        return self.output

    def _mux(self) -> None:
        tracks = self.audio.tracks if self.audio else []
        if not tracks:
            shutil.move(self.video, self.output)
            return
        args = ["-i", str(self.video)]
        for track in tracks:
            lead = max((self.video_started or track.started) - track.started, 0)
            args += ["-ss", f"{lead:.3f}", "-i", str(track.path)]
        inputs = "".join(f"[{i}:a]" for i in range(1, len(tracks) + 1))
        mix = f"{inputs}amix=inputs={len(tracks)}:duration=longest:normalize=0[a]"
        args += ["-filter_complex", mix, "-map", "0:v", "-map", "[a]", "-c:v", "copy",
                 "-c:a", "aac", "-b:a", "192k", "-ar", "48000", str(self.output)]
        result = run_ffmpeg(args)
        if result.returncode:
            raise RuntimeError(
                f"Audio merge failed. Raw files kept in {self.temp}\n{result.stderr}")


def compress(source: Path) -> Path:
    target = source.with_name(f"{source.stem}_small.mp4")
    codecs = (
        ["-c:v", "libsvtav1", "-preset", "6", "-crf", "40",
         "-svtav1-params", "scm=1"],
        ["-c:v", "libx265", "-preset", "medium", "-crf", "30", "-tag:v", "hvc1"],
    )
    for codec in codecs:
        result = run_ffmpeg(["-i", str(source), *codec, "-pix_fmt", "yuv420p",
                             "-g", "300", "-c:a", "libopus", "-b:a", "48k",
                             str(target)])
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


class App:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.screen = (root.winfo_screenwidth(), root.winfo_screenheight())
        self.encoder = pick_encoder()
        self.use_dda = ddagrab_works()
        self.recording: Recording | None = None
        self.busy = False
        self.region: Area | None = None
        self.windows: dict[str, Area] = {}
        self.events: queue.Queue[Callable[[], None]] = queue.Queue()

        self.mode = tk.StringVar(value="Full screen")
        self.window = tk.StringVar()
        self.fps = tk.IntVar(value=60)
        self.brightness = tk.IntVar(value=0)
        self.contrast = tk.IntVar(value=0)
        self.system = tk.BooleanVar(value=pyaudio is not None)
        self.mic = tk.BooleanVar(value=pyaudio is not None)
        self.status = tk.StringVar(
            value=f"Ready | {self.encoder} | {'ddagrab' if self.use_dda else 'gdigrab'}")
        self._build()
        threading.Thread(target=self._hotkeys, daemon=True).start()
        root.protocol("WM_DELETE_WINDOW", self.close)
        self._poll()

    def _build(self) -> None:
        self.root.title("Screen Recorder")
        self.root.resizable(False, False)
        f = ttk.Frame(self.root, padding=14)
        f.grid()

        def row(n: int, label: str, widget: tk.Widget) -> None:
            ttk.Label(f, text=label).grid(row=n, column=0, sticky="w", pady=3)
            widget.grid(row=n, column=1, sticky="ew", padx=(10, 0), pady=3)

        mode = ttk.Combobox(f, textvariable=self.mode, state="readonly",
                            values=["Full screen", "Region", "Window"])
        mode.bind("<<ComboboxSelected>>", lambda _: self._mode_changed())
        row(0, "Capture", mode)
        self.window_box = ttk.Combobox(
            f, textvariable=self.window, state="disabled", width=36,
            postcommand=self._refresh_windows)
        row(1, "Window", self.window_box)
        row(2, "FPS", ttk.Combobox(f, textvariable=self.fps, state="readonly",
                                   values=[30, 60]))
        for n, (label, var) in enumerate(
                [("Brightness", self.brightness), ("Contrast", self.contrast)], 3):
            row(n, label, tk.Scale(f, from_=-50, to=50, orient="horizontal",
                                   variable=var))
        audio = ttk.Frame(f)
        state = "normal" if pyaudio else "disabled"
        for text, var in (("System", self.system), ("Mic", self.mic)):
            ttk.Checkbutton(audio, text=text, variable=var, state=state).pack(
                side="left", padx=(0, 10))
        row(5, "Audio", audio)
        self.record_button = ttk.Button(f, text="● Record", command=self.toggle)
        self.record_button.grid(row=6, column=0, columnspan=2, sticky="ew", pady=(10, 3))
        ttk.Button(f, text="Screenshot", command=self.screenshot).grid(
            row=7, column=0, sticky="ew")
        ttk.Button(f, text="Compress video…", command=self.compress_file).grid(
            row=7, column=1, sticky="ew", padx=(10, 0))
        ttk.Label(f, textvariable=self.status, wraplength=340).grid(
            row=8, column=0, columnspan=2, sticky="w", pady=(10, 0))

    def _refresh_windows(self) -> None:
        self.windows = window_areas()
        self.window_box["values"] = list(self.windows)

    def _mode_changed(self) -> None:
        mode = self.mode.get()
        self.window_box["state"] = "readonly" if mode == "Window" else "disabled"
        if mode == "Region":
            self._select_region()

    def _select_region(self) -> None:
        overlay = tk.Toplevel(self.root)
        overlay.overrideredirect(True)
        overlay.geometry(f"{self.screen[0]}x{self.screen[1]}+0+0")
        overlay.attributes("-alpha", 0.3, "-topmost", True)
        canvas = tk.Canvas(overlay, cursor="crosshair", bg="black",
                           highlightthickness=0)
        canvas.pack(fill="both", expand=True)
        start = [0, 0]

        def press(e: tk.Event) -> None:
            start[:] = e.x, e.y
            canvas.create_rectangle(e.x, e.y, e.x, e.y, outline="red", width=2,
                                    tags="box")

        def release(e: tk.Event) -> None:
            x, y = start
            self.region = Area(min(x, e.x), min(y, e.y), abs(e.x - x), abs(e.y - y))
            self.status.set(f"Region: {self.region.w}x{self.region.h}")
            overlay.destroy()

        canvas.bind("<ButtonPress-1>", press)
        canvas.bind("<B1-Motion>",
                    lambda e: canvas.coords("box", *start, e.x, e.y))
        canvas.bind("<ButtonRelease-1>", release)
        overlay.bind("<Escape>", lambda _: overlay.destroy())
        overlay.focus_force()

    def _area(self) -> Area:
        if self.mode.get() == "Region":
            if not self.region:
                raise ValueError("Select a region first.")
            return self.region.clipped(*self.screen)
        if self.mode.get() == "Window":
            area = window_areas().get(self.window.get())
            if not area:
                raise ValueError("Select an open window first.")
            return area.clipped(*self.screen)
        return Area(0, 0, *self.screen).clipped(*self.screen)

    def toggle(self) -> None:
        if self.busy:
            return
        if self.recording:
            self._stop()
            return
        try:
            area = self._area()
            self.root.iconify()
            self.root.update()
            time.sleep(0.3)
            self.recording = Recording(
                area, self.fps.get(), self.encoder, self.use_dda,
                self.brightness.get(), self.contrast.get(),
                self.system.get(), self.mic.get())
        except (ValueError, OSError, LookupError) as error:
            self.root.deiconify()
            messagebox.showerror("Cannot record", str(error))
            return
        self.record_button["text"] = "■ Stop"
        self.status.set("Recording… Ctrl+Alt+R to stop")

    def _stop(self) -> None:
        recording, self.recording = self.recording, None
        self.record_button["text"] = "● Record"
        self.root.deiconify()
        self._background("Saving…", recording.stop)

    def _background(self, message: str, job: Callable[[], Path]) -> None:
        self.busy = True
        self.status.set(message)

        def done(text: str) -> None:
            self.busy = False
            self.status.set(text)

        def work() -> None:
            try:
                text = f"Saved: {job()}"
            except (RuntimeError, OSError, subprocess.TimeoutExpired) as error:
                text = str(error)
            self.events.put(lambda: done(text))

        threading.Thread(target=work).start()

    def screenshot(self) -> None:
        if self.busy:
            return
        try:
            area = self._area()
        except ValueError as error:
            messagebox.showerror("Screenshot", str(error))
            return
        was_visible = self.root.state() == "normal"
        if was_visible:
            self.root.iconify()
            self.root.update()
            time.sleep(0.3)
        OUT_DIR.mkdir(parents=True, exist_ok=True)
        path = OUT_DIR / f"shot_{time.strftime('%Y%m%d_%H%M%S')}.png"
        result = run_ffmpeg([*source_args(area, 30, self.use_dda),
                             "-frames:v", "1", str(path)])
        if was_visible:
            self.root.deiconify()
        self.status.set(result.stderr[-300:] if result.returncode else f"Saved: {path}")

    def compress_file(self) -> None:
        if self.busy or self.recording:
            return
        name = filedialog.askopenfilename(
            initialdir=OUT_DIR, filetypes=[("Video", "*.mkv *.mp4")])
        if name:
            self._background("Compressing… this can take a while",
                             lambda: compress(Path(name)))

    def _hotkeys(self) -> None:
        user32 = ctypes.windll.user32
        actions = {1: self.toggle, 2: self.screenshot}
        ctrl_alt_norepeat = 0x0002 | 0x0001 | 0x4000
        for key_id, key in ((1, "R"), (2, "S")):
            if not user32.RegisterHotKey(None, key_id, ctrl_alt_norepeat, ord(key)):
                self.events.put(lambda k=key: self.status.set(
                    f"Ctrl+Alt+{k} is used by another app"))
        message = wintypes.MSG()
        while user32.GetMessageW(ctypes.byref(message), None, 0, 0) > 0:
            if message.message == 0x0312:
                self.events.put(actions[message.wParam])

    def _poll(self) -> None:
        while not self.events.empty():
            self.events.get()()
        if self.recording and self.recording.process.poll() is not None:
            self._stop()
        self.root.after(100, self._poll)

    def close(self) -> None:
        if self.recording:
            self._stop()
        if self.busy:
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
