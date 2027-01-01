import { invoke } from "@tauri-apps/api/core";

const el = <T extends HTMLElement>(id: string) => document.getElementById(id) as T;

const state = {
  source: "full",
  fps: "auto",
  preset: "gpu",
  color: "420",
  compress: "small",
  yt: "2160",
  sysAudio: true,
  micAudio: false,
  brightness: 0,
  contrast: 0,
  region: null as [number, number, number, number] | null,
};

const selDisplay = el<HTMLSelectElement>("sel-display");
const selWindow = el<HTMLSelectElement>("sel-window");
const selMic = el<HTMLSelectElement>("sel-mic");
const micRow = el("mic-row");
const summaryEl = el("summary");
const statusEl = el("status");
const rngBright = el<HTMLInputElement>("rng-bright");
const rngContrast = el<HTMLInputElement>("rng-contrast");
const valBright = el("val-bright");
const valContrast = el("val-contrast");

const btnRecord = el<HTMLButtonElement>("btn-record");
const btnShot = el<HTMLButtonElement>("btn-shot");
const btnTrim = el<HTMLButtonElement>("btn-trim");
const btnCompress = el<HTMLButtonElement>("btn-compress");
const btnYoutube = el<HTMLButtonElement>("btn-youtube");
const btnShots = el<HTMLButtonElement>("btn-shots");

const clockEl = el("clock");
const mbEl = el("mb");
const barFpsEl = el("bar-fps");
const barSysEl = el("bar-sys");
const dotEl = el("dot");
const pauseBtn = el<HTMLButtonElement>("pause");
const hideBarBtn = el<HTMLButtonElement>("hide-bar");
const stopBtn = el<HTMLButtonElement>("stop");

let activeMs = 0;
let lastTick = 0;
let timer: number | undefined;
let telemetryTimer: number | undefined;
let paused = false;
let targetFpsNum = 60;
let hasFfmpeg = false;
let hwEncoder = "libx264";
let autoFpsNum = 60;
let displayHzMap: Record<string, number> = {};

function bindSegmented(id: string, key: keyof typeof state, onChange?: (v: string) => void): void {
  const wrap = el(id);
  wrap.querySelectorAll("button").forEach((btn) => {
    btn.addEventListener("click", () => {
      wrap.querySelectorAll("button").forEach((b) => b.classList.remove("active"));
      btn.classList.add("active");
      const val = btn.dataset.v || "";
      (state[key] as string) = val;
      updateSummary();
      if (onChange) onChange(val);
    });
  });
}

function computeSelectedAutoFps(): number {
  const hz = displayHzMap[selDisplay.value] ?? autoFpsNum ?? 60;
  if (hwEncoder === "h264_nvenc" || hwEncoder === "h264_qsv" || hwEncoder === "h264_amf") {
    return Math.max(24, Math.min(120, hz));
  }
  return Math.max(24, Math.min(autoFpsNum, hz));
}

function updateSummary(): void {
  const srcName = state.source === "full"
    ? "Full screen"
    : state.source === "region"
      ? (state.region ? `Region ${state.region[2]}×${state.region[3]}` : "Region")
      : "Window";
  const fpsName = state.fps === "auto" ? `Auto (${computeSelectedAutoFps()} fps)` : `${state.fps} fps`;
  const preName = state.preset === "gpu" ? `GPU (${hwEncoder})` : state.preset === "lossless" ? "Lossless" : "Sharp text";
  const audName = state.sysAudio && state.micAudio
    ? "Sys + Mic"
    : state.sysAudio
      ? "System audio"
      : state.micAudio
        ? "Mic only"
        : "Muted";
  summaryEl.innerHTML = `${srcName}, ${fpsName}, ${preName}<br>Color ${state.color === "444" ? "4:4:4" : "4:2:0"} · ${audName} · YT ${state.yt === "2160" ? "4K" : "1440p"}`;
}

bindSegmented("seg-source", "source");
bindSegmented("seg-fps", "fps");
bindSegmented("seg-preset", "preset");
bindSegmented("seg-color", "color");
bindSegmented("seg-compress", "compress");
bindSegmented("seg-yt", "yt");

el("tog-sys").onclick = () => {
  state.sysAudio = !state.sysAudio;
  el("sw-sys").classList.toggle("on", state.sysAudio);
  el("sys-txt").textContent = state.sysAudio ? "On" : "Off";
  el("sys-txt").style.color = state.sysAudio ? "#30d158" : "#98a0b3";
  updateSummary();
};

el("tog-mic").onclick = () => {
  state.micAudio = !state.micAudio;
  el("sw-mic").classList.toggle("on", state.micAudio);
  el("mic-txt").textContent = state.micAudio ? "On" : "Off";
  el("mic-txt").style.color = state.micAudio ? "#30d158" : "#98a0b3";
  micRow.style.display = state.micAudio ? "flex" : "none";
  updateSummary();
};

selDisplay.onchange = () => updateSummary();

rngBright.oninput = () => {
  state.brightness = Number(rngBright.value);
  valBright.textContent = String(state.brightness);
};
rngContrast.oninput = () => {
  state.contrast = Number(rngContrast.value);
  valContrast.textContent = String(state.contrast);
};

async function refreshEnv(): Promise<void> {
  try {
    const [displays, windows, mics, ff, hw, recFps] = await invoke<
      [[string, string, number][], [string, string][], string[], boolean, string, number]
    >("get_env_info");
    hasFfmpeg = ff;
    hwEncoder = hw;
    autoFpsNum = recFps;
    displayHzMap = {};

    selDisplay.innerHTML = "";
    for (const [id, label, hz] of displays) {
      displayHzMap[id] = hz;
      const o = document.createElement("option");
      o.value = id;
      o.textContent = label;
      selDisplay.appendChild(o);
    }
    selWindow.innerHTML = "";
    for (const [id, label] of windows) {
      const o = document.createElement("option");
      o.value = id;
      o.textContent = label;
      selWindow.appendChild(o);
    }
    selMic.innerHTML = "";
    for (const m of mics) {
      const o = document.createElement("option");
      o.value = m;
      o.textContent = m;
      selMic.appendChild(o);
    }
    updateSummary();
    statusEl.textContent = `Ready | Encoder: ${hwEncoder} | Auto: ${computeSelectedAutoFps()} fps | Mics: ${mics.length}`;
  } catch (e) {
    statusEl.textContent = `Init error: ${e}`;
  }
}

// ---------------- Region Picker ----------------
const pickCanvas = el<HTMLCanvasElement>("pick-canvas");
const pickCancel = el<HTMLButtonElement>("pick-cancel");
const pickInfo = el("pick-info");
let pickImg: HTMLImageElement | null = null;
let pickScreenW = 1600;
let pickScreenH = 900;
let pickDrag: { sx: number; sy: number; cx: number; cy: number } | null = null;
let pendingAfterPick: ((reg: [number, number, number, number]) => Promise<void>) | null = null;

function drawPicker(): void {
  const ctx = pickCanvas.getContext("2d");
  if (!ctx || !pickImg) return;
  const r = pickCanvas.getBoundingClientRect();
  pickCanvas.width = Math.max(1, Math.round(r.width));
  pickCanvas.height = Math.max(1, Math.round(r.height));
  ctx.drawImage(pickImg, 0, 0, pickCanvas.width, pickCanvas.height);
  ctx.fillStyle = "rgba(0,0,0,0.38)";
  ctx.fillRect(0, 0, pickCanvas.width, pickCanvas.height);
  if (pickDrag) {
    const x = Math.min(pickDrag.sx, pickDrag.cx);
    const y = Math.min(pickDrag.sy, pickDrag.cy);
    const w = Math.abs(pickDrag.cx - pickDrag.sx);
    const h = Math.abs(pickDrag.cy - pickDrag.sy);
    if (w > 2 && h > 2) {
      ctx.save();
      ctx.beginPath();
      ctx.rect(x, y, w, h);
      ctx.clip();
      ctx.drawImage(pickImg, 0, 0, pickCanvas.width, pickCanvas.height);
      ctx.restore();
      ctx.strokeStyle = "#0a84ff";
      ctx.lineWidth = 2;
      ctx.strokeRect(x, y, w, h);
      const rx = Math.round((x / pickCanvas.width) * pickScreenW);
      const ry = Math.round((y / pickCanvas.height) * pickScreenH);
      const rw = Math.round((w / pickCanvas.width) * pickScreenW) & ~1;
      const rh = Math.round((h / pickCanvas.height) * pickScreenH) & ~1;
      pickInfo.textContent = `Selection: ${rw}×${rh} at (${rx}, ${ry})`;
    }
  }
}

async function openPicker(onPicked: (reg: [number, number, number, number]) => Promise<void>): Promise<void> {
  try {
    pendingAfterPick = onPicked;
    const [w, h, dataUrl] = await invoke<[number, number, string]>("preview_screen", {
      target: selDisplay.value || "monitor:0",
    });
    pickScreenW = w;
    pickScreenH = h;
    pickDrag = null;
    pickImg = new Image();
    pickImg.onload = () => {
      document.body.classList.add("picker-mode");
      void invoke("set_window_mode", { mode: "region" }).then(() => setTimeout(drawPicker, 50));
    };
    pickImg.src = dataUrl;
  } catch (e) {
    pendingAfterPick = null;
    statusEl.textContent = `Region preview error: ${e}`;
  }
}

function closePicker(): void {
  document.body.classList.remove("picker-mode");
  pickDrag = null;
  pendingAfterPick = null;
  void invoke("set_window_mode", { mode: "main" });
}

pickCanvas.addEventListener("mousedown", (e) => {
  const r = pickCanvas.getBoundingClientRect();
  pickDrag = { sx: e.clientX - r.left, sy: e.clientY - r.top, cx: e.clientX - r.left, cy: e.clientY - r.top };
  drawPicker();
});
pickCanvas.addEventListener("mousemove", (e) => {
  if (!pickDrag) return;
  const r = pickCanvas.getBoundingClientRect();
  pickDrag.cx = Math.max(0, Math.min(r.width, e.clientX - r.left));
  pickDrag.cy = Math.max(0, Math.min(r.height, e.clientY - r.top));
  drawPicker();
});
pickCanvas.addEventListener("mouseup", () => {
  if (!pickDrag) return;
  const x = Math.min(pickDrag.sx, pickDrag.cx);
  const y = Math.min(pickDrag.sy, pickDrag.cy);
  const w = Math.abs(pickDrag.cx - pickDrag.sx);
  const h = Math.abs(pickDrag.cy - pickDrag.sy);
  const rx = Math.round((x / pickCanvas.width) * pickScreenW);
  const ry = Math.round((y / pickCanvas.height) * pickScreenH);
  const rw = Math.round((w / pickCanvas.width) * pickScreenW) & ~1;
  const rh = Math.round((h / pickCanvas.height) * pickScreenH) & ~1;
  const cb = pendingAfterPick;
  closePicker();
  if (rw >= 32 && rh >= 32) {
    state.region = [rx, ry, rw, rh];
    updateSummary();
    statusEl.textContent = `Region set: ${rw}×${rh} at (${rx}, ${ry})`;
    if (cb) void cb(state.region);
  }
});
pickCancel.onclick = closePicker;
window.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && document.body.classList.contains("picker-mode")) closePicker();
});

// ---------------- Screenshot Viewer ----------------
const shotCanvas = el<HTMLCanvasElement>("shot-canvas");
const shotTitle = el("shot-title");
const shotMeta = el("shot-meta");
const shotPathEl = el("shot-path");
const ZOOM_LEVELS = [0, 1, 2, 4, 8, 12, 16];
let shotImg: HTMLImageElement | null = null;
let currentShotPath = "";
let zoomIdx = 0;
let exactMode = false;
let panX = 0;
let panY = 0;
let shotDrag: { x: number; y: number; px: number; py: number } | null = null;

function drawShot(): void {
  const ctx = shotCanvas.getContext("2d");
  if (!ctx || !shotImg) return;
  const r = shotCanvas.getBoundingClientRect();
  shotCanvas.width = Math.max(1, Math.round(r.width));
  shotCanvas.height = Math.max(1, Math.round(r.height));
  ctx.fillStyle = "#000";
  ctx.fillRect(0, 0, shotCanvas.width, shotCanvas.height);
  const z = ZOOM_LEVELS[zoomIdx];
  ctx.imageSmoothingEnabled = !exactMode && z < 2;
  if (z === 0) {
    const s = Math.min(shotCanvas.width / shotImg.width, shotCanvas.height / shotImg.height);
    const dw = shotImg.width * s;
    const dh = shotImg.height * s;
    ctx.drawImage(shotImg, (shotCanvas.width - dw) / 2, (shotCanvas.height - dh) / 2, dw, dh);
    el("z-label").textContent = "Fit";
  } else {
    const dw = shotImg.width * z;
    const dh = shotImg.height * z;
    ctx.drawImage(shotImg, shotCanvas.width / 2 - dw / 2 + panX, shotCanvas.height / 2 - dh / 2 + panY, dw, dh);
    el("z-label").textContent = `${z * 100}%${exactMode || z >= 2 ? " · Exact" : ""}`;
  }
}

el("z-out").onclick = () => { zoomIdx = Math.max(0, zoomIdx - 1); drawShot(); };
el("z-in").onclick = () => { zoomIdx = Math.min(ZOOM_LEVELS.length - 1, zoomIdx + 1); drawShot(); };
el("z-fit").onclick = () => { zoomIdx = 0; panX = 0; panY = 0; drawShot(); };
el("z-100").onclick = () => { zoomIdx = 1; panX = 0; panY = 0; drawShot(); };
el("z-mode").onclick = () => {
  exactMode = !exactMode;
  el("z-mode").textContent = exactMode ? "Exact" : "Sharp";
  drawShot();
};
shotCanvas.addEventListener("wheel", (e) => {
  e.preventDefault();
  zoomIdx = Math.max(0, Math.min(ZOOM_LEVELS.length - 1, zoomIdx + (e.deltaY < 0 ? 1 : -1)));
  drawShot();
});
shotCanvas.addEventListener("mousedown", (e) => {
  if (ZOOM_LEVELS[zoomIdx] !== 0) shotDrag = { x: e.clientX, y: e.clientY, px: panX, py: panY };
});
shotCanvas.addEventListener("mousemove", (e) => {
  if (!shotDrag) return;
  panX = shotDrag.px + (e.clientX - shotDrag.x);
  panY = shotDrag.py + (e.clientY - shotDrag.y);
  drawShot();
});
window.addEventListener("mouseup", () => { shotDrag = null; });

function showShotViewer(path: string, w: number, h: number, size: number, dataUrl: string, title: string): void {
  currentShotPath = path;
  zoomIdx = 0;
  panX = 0;
  panY = 0;
  shotTitle.textContent = title;
  shotMeta.textContent = `${w}×${h} · ${(size / 1024).toFixed(0)} KB · Lossless PNG`;
  shotPathEl.textContent = path;
  shotImg = new Image();
  shotImg.onload = () => {
    document.body.classList.add("viewer-mode");
    void invoke("set_window_mode", { mode: "viewer" }).then(() => setTimeout(drawShot, 50));
  };
  shotImg.src = dataUrl;
}

el("shot-back").onclick = () => {
  document.body.classList.remove("viewer-mode");
  void invoke("set_window_mode", { mode: "main" });
};
el("shot-copy").onclick = async () => {
  if (!currentShotPath) return;
  const ok = await invoke<boolean>("copy_screenshot", { path: currentShotPath });
  shotTitle.textContent = ok ? "Copied to clipboard" : "Copy failed";
};
el("shot-open").onclick = () => { if (currentShotPath) void invoke("open_file", { path: currentShotPath }); };
el("shot-folder").onclick = () => void invoke("open_folder");
el("shot-4x").onclick = async () => {
  if (!currentShotPath) return;
  const b = el<HTMLButtonElement>("shot-4x");
  b.disabled = true;
  try {
    const out = await invoke<string>("render_4x", { path: currentShotPath });
    shotTitle.textContent = `Saved 4x render: ${out.split("\\").pop()}`;
  } catch (e) {
    shotTitle.textContent = `Render 4x error: ${e}`;
  }
  b.disabled = false;
};

async function doScreenshot(reg: [number, number, number, number] | null): Promise<void> {
  btnShot.disabled = true;
  try {
    const target = state.source === "window"
      ? (selWindow.value || "monitor:0")
      : (selDisplay.value || "monitor:0");
    const [path, w, h, size, copied, dataUrl] = await invoke<[string, number, number, number, boolean, string]>(
      "take_screenshot",
      { target, region: reg },
    );
    showShotViewer(path, w, h, size, dataUrl, copied ? "Screenshot captured & copied" : "Screenshot captured");
  } catch (e) {
    statusEl.textContent = `Screenshot error: ${e}`;
  }
  btnShot.disabled = false;
}

btnShot.onclick = () => {
  if (state.source === "region") {
    void openPicker(async (reg) => { await doScreenshot(reg); });
  } else {
    void doScreenshot(null);
  }
};

btnShots.onclick = async () => {
  try {
    const files = await invoke<[string, string, number][]>("list_files", { kind: "shots" });
    if (!files.length) {
      statusEl.textContent = "No screenshots found in Videos\\Recordings yet.";
      return;
    }
    const [path, name] = files[0];
    const [w, h, size, dataUrl] = await invoke<[number, number, number, string]>("load_screenshot", { path });
    showShotViewer(path, w, h, size, dataUrl, `Latest screenshot: ${name}`);
  } catch (e) {
    statusEl.textContent = `Screenshots error: ${e}`;
  }
};

// ---------------- Export (Trim / Compress / YouTube) ----------------
let expKind: "trim" | "compress" | "youtube" = "trim";
let expSelectedPath = "";

async function openExport(kind: "trim" | "compress" | "youtube"): Promise<void> {
  expKind = kind;
  expSelectedPath = "";
  el("exp-title").textContent = kind === "trim"
    ? "Trim video"
    : kind === "compress"
      ? `Compress video (${state.compress})`
      : `YouTube copy (${state.yt === "2160" ? "4K" : "1440p"})`;
  el("trim-fields").style.display = kind === "trim" ? "flex" : "none";
  el("yt-seo-fields").style.display = kind === "youtube" ? "block" : "none";
  el("exp-note").textContent = "";
  const listEl = el("exp-list");
  listEl.innerHTML = "";
  try {
    const files = await invoke<[string, string, number][]>("list_files", { kind: "videos" });
    for (const [p, name, size] of files) {
      const div = document.createElement("div");
      div.className = "file-item";
      div.innerHTML = `<span>${name}</span><span>${(size / 1_048_576).toFixed(1)} MB</span>`;
      div.onclick = () => {
        listEl.querySelectorAll(".file-item").forEach((x) => x.classList.remove("sel"));
        div.classList.add("sel");
        expSelectedPath = p;
      };
      listEl.appendChild(div);
    }
    if (!files.length) listEl.innerHTML = '<div class="file-item">No recordings found.</div>';
  } catch (e) {
    el("exp-note").textContent = `Error: ${e}`;
  }
  document.body.classList.add("export-mode");
}

el("exp-back").onclick = () => document.body.classList.remove("export-mode");
el("exp-run").onclick = async () => {
  if (!expSelectedPath) {
    el("exp-note").textContent = "Please click a video file first.";
    return;
  }
  const runBtn = el<HTMLButtonElement>("exp-run");
  runBtn.disabled = true;
  el("exp-note").textContent = "Processing with FFmpeg… please wait.";
  try {
    let out = "";
    if (expKind === "trim") {
      const s = Number(el<HTMLInputElement>("trim-start").value);
      const e = Number(el<HTMLInputElement>("trim-end").value);
      out = await invoke<string>("run_trim", { path: expSelectedPath, startSec: s, endSec: e });
    } else if (expKind === "compress") {
      out = await invoke<string>("run_compress", { path: expSelectedPath, level: state.compress });
    } else {
      const seoTitle = el<HTMLInputElement>("yt-title").value;
      const seoTags = el<HTMLInputElement>("yt-tags").value;
      out = await invoke<string>("run_youtube", {
        path: expSelectedPath,
        height: Number(state.yt),
        seoTitle: seoTitle || null,
        seoTags: seoTags || null,
      });
    }
    el("exp-note").textContent = `Done! Saved: ${out}`;
  } catch (e) {
    el("exp-note").textContent = `Export failed: ${e}`;
  }
  runBtn.disabled = false;
};

btnTrim.onclick = () => void openExport("trim");
btnCompress.onclick = () => void openExport("compress");
btnYoutube.onclick = () => void openExport("youtube");

// ---------------- Recording Controls ----------------
function formatTime(ms: number): string {
  const s = Math.floor(ms / 1000);
  return [Math.floor(s / 60), s % 60].map((n) => String(n).padStart(2, "0")).join(":");
}

async function tick(): Promise<void> {
  const now = Date.now();
  if (!paused) activeMs += now - lastTick;
  lastTick = now;
  clockEl.textContent = formatTime(activeMs);
  try {
    const [bytes, frames] = await invoke<[number, number]>("recording_stats");
    mbEl.textContent = `${(bytes / 1_048_576).toFixed(1)} MB`;
    const secs = Math.max(activeMs / 1000, 0.5);
    barFpsEl.textContent = frames > 0 ? `${(frames / secs).toFixed(1)}/${targetFpsNum} fps` : `${targetFpsNum} fps`;
  } catch {
    // ignore
  }
}

async function pollTelemetry(): Promise<void> {
  try {
    const [cpu, temp] = await invoke<[number | null, number | null]>("get_telemetry");
    const c = cpu !== null ? `${cpu}%` : "--%";
    barSysEl.textContent = temp !== null ? `CPU ${c} · ${temp}°C` : `CPU ${c}`;
  } catch {
    // ignore
  }
}

hideBarBtn.onclick = () => void invoke("hide_bar");

async function doRecord(reg: [number, number, number, number] | null): Promise<void> {
  btnRecord.disabled = true;
  try {
    const target = state.source === "window"
      ? (selWindow.value || "monitor:0")
      : (selDisplay.value || "monitor:0");
    const fpsNum = state.fps === "auto" ? computeSelectedAutoFps() : Number(state.fps);
    targetFpsNum = fpsNum;

    const [path, canPause] = await invoke<[string, boolean]>("start", {
      fps: fpsNum,
      preset: state.preset,
      colorMode: state.color,
      target,
      brightness: state.brightness,
      contrast: state.contrast,
      region: reg,
      systemAudio: state.sysAudio,
      micAudio: state.micAudio,
      micDevice: state.micAudio ? (selMic.value || null) : null,
    });
    activeMs = 0;
    lastTick = Date.now();
    paused = false;
    pauseBtn.textContent = "Pause";
    pauseBtn.style.display = canPause ? "inline-block" : "none";
    dotEl.classList.remove("paused");
    clockEl.textContent = "00:00";
    mbEl.textContent = "0.0 MB";
    barFpsEl.textContent = `${fpsNum} fps`;
    barSysEl.textContent = "CPU --%";
    timer = window.setInterval(() => void tick(), 500);
    void pollTelemetry();
    telemetryTimer = window.setInterval(() => void pollTelemetry(), 2500);
    document.body.classList.add("recording");
    statusEl.textContent = `Recording to ${path}`;
  } catch (e) {
    statusEl.textContent = `Error: ${e}`;
  }
  btnRecord.disabled = false;
}

btnRecord.onclick = () => {
  if (state.source === "region") {
    void openPicker(async (reg) => { await doRecord(reg); });
  } else {
    void doRecord(null);
  }
};

pauseBtn.onclick = async () => {
  pauseBtn.disabled = true;
  try {
    paused = await invoke<boolean>("set_paused", { paused: !paused });
    pauseBtn.textContent = paused ? "Resume" : "Pause";
    dotEl.classList.toggle("paused", paused);
  } catch (e) {
    statusEl.textContent = `Pause error: ${e}`;
  }
  pauseBtn.disabled = false;
};

stopBtn.onclick = async () => {
  stopBtn.disabled = true;
  try {
    if (timer !== undefined) {
      window.clearInterval(timer);
      timer = undefined;
    }
    if (telemetryTimer !== undefined) {
      window.clearInterval(telemetryTimer);
      telemetryTimer = undefined;
    }
    const [path, frames] = await invoke<[string, number]>("stop");
    document.body.classList.remove("recording");
    const secs = Math.max(activeMs / 1000, 0.1);
    statusEl.textContent = frames > 0
      ? `Saved ${path} | ${frames} frames (${(frames / secs).toFixed(1)} fps avg)`
      : `Saved ${path} (${state.preset}, ${state.color})`;
  } catch (e) {
    document.body.classList.remove("recording");
    statusEl.textContent = `Error: ${e}`;
  }
  stopBtn.disabled = false;
};

updateSummary();
void refreshEnv();
