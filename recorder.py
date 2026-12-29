"""Upgrade layer for recorder.py. Keep both files in one folder; run: python recorder_pro.py"""
import os
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, ttk

import recorder as r

BG, CARD, FG, MUTED, RED = "#15171c", "#20232b", "#f2f3f5", "#9aa0ab", "#ff453a"
NORMAL, SHARP, MAX = "Normal (GPU)", "Sharp text (CPU)", "Max (near-lossless, large file)"

# Much lower CRF than before: the old Small level (CRF 50) smeared fine detail.
r.SIZE_LEVELS.clear()
r.SIZE_LEVELS.update({"Sharp": (24, 0, "128k"), "Balanced": (32, 0, "96k"),
                      "Small": (42, 0, "48k"), "Tiny": (55, 15, "24k")})

_source, _join, _Bar = r.source_args, r.join, r.Bar
_begin = r.App._begin
options = {"cursor": True, "mp4": False}
FOLDER_FILE = Path.home() / ".recorder_folder"
try:
    r.OUT_DIR = Path(FOLDER_FILE.read_text(encoding="utf-8").strip() or r.OUT_DIR)
except OSError:
    pass


def source_args(area, fps, use_dda):
    args, mouse = _source(area, fps, use_dda), int(options["cursor"])
    if use_dda:
        args[-1] = args[-1].replace(",hwdownload", f":draw_mouse={mouse},hwdownload")
    else:
        args[-2:-2] = ["-draw_mouse", str(mouse)]
    return args


def join(parts, folder):
    path = _join(parts, folder)
    if options["mp4"]:
        target = path.with_suffix(".mp4")
        if r.run_ffmpeg(["-i", str(path), "-c", "copy", "-movflags", "+faststart",
                         str(target)]).returncode == 0:
            path.unlink()
            return target
    return path


class MovableBar(_Bar):
    """Drag the bar anywhere by its dot, clock or background."""

    def __init__(self, app):
        super().__init__(app)
        tk.Button(self, text="📷", bg="#202020", fg="white", bd=0, padx=8,
                  command=app.screenshot).pack(side="left", padx=4)
        self.configure(cursor="fleur")
        self.bind("<ButtonPress-1>", self._grab)
        self.bind("<B1-Motion>", self._drag)
        self.offset = None

    def _grab(self, e):
        self.offset = None if isinstance(e.widget, tk.Button) else (
            e.x_root - self.winfo_x(), e.y_root - self.winfo_y())

    def _drag(self, e):
        if self.offset:
            self.geometry(f"+{e.x_root - self.offset[0]}+{e.y_root - self.offset[1]}")


def begin(self, area):
    def start():
        mode, fps = self.quality.get(), self.fps.get()
        options.update(cursor=self.cursor.get(), mp4=self.mp4.get())
        r.SHARP_QUALITY = ["-preset", "ultrafast",
                           *(["-qp", "0"] if mode == MAX else ["-crf", "14"])]
        self.max_height = 10 ** 6  # never downscale: always native resolution
        if mode == MAX:
            self.quality.set(SHARP)
        if fps == "Auto" and mode != NORMAL:
            self.fps.set("30")
        _begin(self, area)
        self.quality.set(mode)
        self.fps.set(fps)

    def count(n):
        if n:
            label["text"] = str(n)
            self.root.after(1000, count, n - 1)
        else:
            pop.destroy()
            self.root.update()
            self.selecting = False
            start()

    seconds = int(self.delay.get())
    if not seconds:
        return start()
    self.selecting = True
    self.root.withdraw()
    pop = tk.Toplevel(self.root, bg=BG)
    pop.overrideredirect(True)
    pop.attributes("-topmost", True)
    pop.geometry(f"160x140+{self.screen[0] // 2 - 80}+{self.screen[1] // 2 - 70}")
    label = tk.Label(pop, bg=BG, fg=FG, font=("Segoe UI", 56, "bold"))
    label.pack(expand=True)
    count(seconds)


def build(self):
    root = self.root
    root.title("Screen Recorder Pro")
    root.configure(bg=BG)
    root.resizable(False, False)
    self.mic.set(False)  # mic off by default, system sound stays on
    self.quality.set(NORMAL)
    self.size.set("Sharp")
    self.delay, self.cursor = tk.StringVar(value="3"), tk.BooleanVar(value=True)
    self.mp4 = tk.BooleanVar(value=True)
    self.status.set(f"Ready  •  {self.encoder}  •  Auto {self.auto_fps} FPS  •  native resolution")

    s = ttk.Style(root)
    s.theme_use("clam")
    s.configure(".", background=CARD, foreground=FG, font=("Segoe UI", 10))
    s.configure("TButton", background="#2d313b", padding=8, borderwidth=0)
    s.map("TButton", background=[("active", "#3b404d")])
    s.configure("Rec.TButton", background=RED, font=("Segoe UI", 13, "bold"), padding=12)
    s.map("Rec.TButton", background=[("active", "#ff6a61")])
    s.configure("TCombobox", fieldbackground=BG, arrowcolor=FG)
    s.map("TCombobox", fieldbackground=[("readonly", BG)], foreground=[("readonly", FG)])
    s.map("TCheckbutton", background=[("active", CARD)])

    def card(title):
        tk.Label(root, text=title, bg=BG, fg=MUTED, font=("Segoe UI", 9, "bold")).pack(
            anchor="w", padx=16, pady=(8, 2))
        frame = ttk.Frame(root, padding=10)
        frame.pack(fill="x", padx=14)
        frame.columnconfigure(1, weight=1)
        return frame

    def combo(parent, row, label, var, values):
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w", padx=(0, 12), pady=3)
        box = ttk.Combobox(parent, textvariable=var, values=values, state="readonly", width=32)
        box.grid(row=row, column=1, sticky="ew", pady=3)
        return box

    ttk.Style(root).configure("TFrame", background=CARD)
    ttk.Button(root, text="●  Start recording   (Ctrl+Alt+R)", style="Rec.TButton",
               command=self.record).pack(fill="x", padx=14, pady=(14, 4))

    c = card("CAPTURE")
    combo(c, 0, "Area", self.mode, ["Full screen", "Region", "Window"])
    windows = combo(c, 1, "Window", self.window, [])

    def refresh():
        self.windows = r.window_areas()
        windows["values"] = list(self.windows)

    windows["postcommand"] = refresh
    combo(c, 2, "Countdown (sec)", self.delay, ["0", "3", "5", "10"])

    v = card("VIDEO")
    combo(v, 0, "Quality", self.quality, [NORMAL, SHARP, MAX])
    combo(v, 1, "FPS", self.fps, ["Auto", "24", "30", "60"])
    for row, (text, var) in enumerate(
            [("Brightness", self.brightness), ("Contrast", self.contrast)], 2):
        ttk.Label(v, text=text).grid(row=row, column=0, sticky="w")
        tk.Scale(v, from_=-50, to=50, orient="horizontal", variable=var, bg=CARD,
                 fg=FG, troughcolor=BG, highlightthickness=0).grid(row=row, column=1, sticky="ew")

    a = card("AUDIO & OUTPUT")
    checks = [("System sound", self.system), ("Mic", self.mic),
              ("Show cursor", self.cursor), ("Save as MP4", self.mp4)]
    for i, (text, var) in enumerate(checks):
        state = "disabled" if i < 2 and not r.pyaudio else "normal"
        ttk.Checkbutton(a, text=text, variable=var, state=state).grid(
            row=i // 2, column=i % 2, sticky="w", pady=2)
    combo(a, 2, "Compress size", self.size, list(r.SIZE_LEVELS))

    def choose():
        folder = filedialog.askdirectory(initialdir=r.OUT_DIR)
        if folder:
            r.OUT_DIR = Path(folder)
            FOLDER_FILE.write_text(folder, encoding="utf-8")
            self.status.set(f"Save folder: {folder}")

    def open_folder():
        r.OUT_DIR.mkdir(parents=True, exist_ok=True)
        os.startfile(r.OUT_DIR)

    bar = tk.Frame(root, bg=BG)
    bar.pack(fill="x", padx=12, pady=10)
    tools = [("✂ Snip", self.screenshot),
             ("Compress", lambda: self.convert(lambda p: r.compress(p, self.size.get()))),
             ("YouTube", lambda: self.convert(r.youtube_copy)),
             ("Folder…", choose), ("Open", open_folder)]
    for text, command in tools:
        ttk.Button(bar, text=text, command=command, width=8).pack(
            side="left", expand=True, fill="x", padx=2)
    tk.Label(root, textvariable=self.status, bg=BG, fg=MUTED, wraplength=420,
             justify="left").pack(anchor="w", padx=16, pady=(0, 10))


r.source_args, r.join, r.Bar = source_args, join, MovableBar
r.App._build, r.App._begin = build, begin

if __name__ == "__main__":
    raise SystemExit(r.main())
