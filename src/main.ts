import { invoke } from "@tauri-apps/api/core";

const el = <T extends HTMLElement>(id: string) => document.getElementById(id) as T;

const targetEl = el<HTMLSelectElement>("target");
const fpsEl = el<HTMLSelectElement>("fps");
const qualityEl = el<HTMLSelectElement>("quality");
const micEl = el<HTMLSelectElement>("mic");
const cursorEl = el<HTMLInputElement>("cursor");
const startBtn = el<HTMLButtonElement>("start");
const shotBtn = el<HTMLButtonElement>("shot");
const refreshBtn = el<HTMLButtonElement>("refresh");
const folderBtn = el<HTMLButtonElement>("folder");
const pickRegionBtn = el<HTMLButtonElement>("pick-region");
const clearRegionBtn = el<HTMLButtonElement>("clear-region");
const regionLabel = el("region-label");
const pauseBtn = el<HTMLButtonElement>("pause");
const stopBtn = el<HTMLButtonElement>("stop");
const statusEl = el("status");
const clockEl = el("clock");
const mbEl = el("mb");
const dotEl = el("dot");

// Region picker elements
const pickCanvas = el<HTMLCanvasElement>("pick-canvas");
const pickCancel = el<HTMLButtonElement>("pick-cancel");
const pickInfo = el("pick-info");

// Screenshot viewer elements
const shotCanvas = el<HTMLCanvasElement>("shot-canvas");
const shotTitle = el("shot-title");
const shotMeta = el("shot-meta");
const shotPathEl = el("shot-path");
const shotBack = el<HTMLButtonElement>("shot-back");
const shotCopyBtn = el<HTMLButtonElement>("shot-copy");
const shotOpenBtn = el<HTMLButtonElement>("shot-open");
const shotFolderBtn = el<HTMLButtonElement>("shot-folder");
const shot4xBtn = el<HTMLButtonElement>("shot-4x");
const zOut = el<HTMLButtonElement>("z-out");
const zFit = el<HTMLButtonElement>("z-fit");
const z100 = el<HTMLButtonElement>("z-100");
const zIn = el<HTMLButtonElement>("z-in");
const zMode = el<HTMLButtonElement>("z-mode");
const zLabel = el("z-label");

let selectedRegion: [number, number, number, number] | null = null;
let activeMs = 0;
let lastTick = 0;
let timer: number | undefined;
let paused = false;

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
    const bytes = await invoke<number>("recording_stats");
    mbEl.textContent = `${(bytes / 1_048_576).toFixed(1)} MB`;
  } catch {
    // ignore transient error
  }
}

async function loadDevices(): Promise<void> {
  const prevTarget = targetEl.value;
  const prevMic = micEl.value;
  try {
    const [targets, mics] = await Promise.all([
      invoke<[string, string][]>("list_targets"),
      invoke<string[]>("list_mics"),
    ]);
    targetEl.innerHTML = "";
    for (const [id, label] of targets) {
      const opt = document.createElement("option");
      opt.value = id;
      opt.textContent = label;
      targetEl.appendChild(opt);
    }
    if (prevTarget && targets.some(([id]) => id === prevTarget)) targetEl.value = prevTarget;

    micEl.innerHTML = '<option value="">Off (No microphone)</option>';
    for (const m of mics) {
      const opt = document.createElement("option");
      opt.value = m;
      opt.textContent = m;
      micEl.appendChild(opt);
    }
    if (prevMic && mics.includes(prevMic)) micEl.value = prevMic;
  } catch (error) {
    statusEl.textContent = `Device refresh error: ${error}`;
  }
}

// ---------------- Freeze-proof In-App Region Picker ----------------
let pickImg: HTMLImageElement | null = null;
let pickScreenW = 1600;
let pickScreenH = 900;
let pickDrag: { sx: number; sy: number; cx: number; cy: number } | null = null;

function drawPicker(): void {
  const ctx = pickCanvas.getContext("2d");
  if (!ctx || !pickImg) return;
  const rect = pickCanvas.getBoundingClientRect();
  pickCanvas.width = Math.max(1, Math.round(rect.width));
  pickCanvas.height = Math.max(1, Math.round(rect.height));
  ctx.clearRect(0, 0, pickCanvas.width, pickCanvas.height);
  ctx.drawImage(pickImg, 0, 0, pickCanvas.width, pickCanvas.height);
  ctx.fillStyle = "rgba(0,0,0,0.35)";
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

async function openPicker(): Promise<void> {
  pickRegionBtn.disabled = true;
  try {
    const [w, h, dataUrl] = await invoke<[number, number, string]>("preview_screen", {
      target: targetEl.value || "monitor:0",
    });
    pickScreenW = w;
    pickScreenH = h;
    pickDrag = null;
    pickImg = new Image();
    pickImg.onload = () => {
      document.body.classList.add("picker-mode");
      void invoke("set_window_mode", { mode: "region" }).then(() => {
        setTimeout(drawPicker, 50);
      });
    };
    pickImg.src = dataUrl;
  } catch (error) {
    statusEl.textContent = `Preview error: ${error}`;
  }
  pickRegionBtn.disabled = false;
}

function closePicker(): void {
  document.body.classList.remove("picker-mode");
  pickDrag = null;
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
  closePicker();
  if (rw >= 32 && rh >= 32) {
    selectedRegion = [rx, ry, rw, rh];
    regionLabel.textContent = `${rw}×${rh} at (${rx}, ${ry})`;
    clearRegionBtn.style.display = "inline-block";
  }
});
pickCancel.onclick = closePicker;
window.addEventListener("keydown", (e) => {
  if (e.key === "Escape" && document.body.classList.contains("picker-mode")) closePicker();
});

pickRegionBtn.onclick = () => void openPicker();
clearRegionBtn.onclick = () => {
  selectedRegion = null;
  regionLabel.textContent = "Full screen";
  clearRegionBtn.style.display = "none";
};

// ---------------- In-App Screenshot Viewer ----------------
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
  const rect = shotCanvas.getBoundingClientRect();
  shotCanvas.width = Math.max(1, Math.round(rect.width));
  shotCanvas.height = Math.max(1, Math.round(rect.height));
  ctx.fillStyle = "#000";
  ctx.fillRect(0, 0, shotCanvas.width, shotCanvas.height);

  const z = ZOOM_LEVELS[zoomIdx];
  ctx.imageSmoothingEnabled = !exactMode && z < 2;
  if (z === 0) {
    const scale = Math.min(shotCanvas.width / shotImg.width, shotCanvas.height / shotImg.height);
    const dw = shotImg.width * scale;
    const dh = shotImg.height * scale;
    ctx.drawImage(shotImg, (shotCanvas.width - dw) / 2, (shotCanvas.height - dh) / 2, dw, dh);
    zLabel.textContent = "Fit";
  } else {
    const dw = shotImg.width * z;
    const dh = shotImg.height * z;
    const dx = shotCanvas.width / 2 - dw / 2 + panX;
    const dy = shotCanvas.height / 2 - dh / 2 + panY;
    ctx.drawImage(shotImg, dx, dy, dw, dh);
    zLabel.textContent = `${z * 100}%${exactMode || z >= 2 ? " · Exact" : ""}`;
  }
}

zOut.onclick = () => { zoomIdx = Math.max(0, zoomIdx - 1); drawShot(); };
zIn.onclick = () => { zoomIdx = Math.min(ZOOM_LEVELS.length - 1, zoomIdx + 1); drawShot(); };
zFit.onclick = () => { zoomIdx = 0; panX = 0; panY = 0; drawShot(); };
z100.onclick = () => { zoomIdx = 1; panX = 0; panY = 0; drawShot(); };
zMode.onclick = () => {
  exactMode = !exactMode;
  zMode.textContent = exactMode ? "Exact" : "Sharp";
  drawShot();
};
shotCanvas.addEventListener("wheel", (e) => {
  e.preventDefault();
  zoomIdx = Math.max(0, Math.min(ZOOM_LEVELS.length - 1, zoomIdx + (e.deltaY < 0 ? 1 : -1)));
  drawShot();
});
shotCanvas.addEventListener("mousedown", (e) => {
  if (ZOOM_LEVELS[zoomIdx] === 0) return;
  shotDrag = { x: e.clientX, y: e.clientY, px: panX, py: panY };
});
shotCanvas.addEventListener("mousemove", (e) => {
  if (!shotDrag) return;
  panX = shotDrag.px + (e.clientX - shotDrag.x);
  panY = shotDrag.py + (e.clientY - shotDrag.y);
  drawShot();
});
window.addEventListener("mouseup", () => { shotDrag = null; });

shotBack.onclick = () => {
  document.body.classList.remove("viewer-mode");
  void invoke("set_window_mode", { mode: "main" });
};
shotCopyBtn.onclick = async () => {
  if (!currentShotPath) return;
  const ok = await invoke<boolean>("copy_screenshot", { path: currentShotPath });
  shotTitle.textContent = ok ? "Copied to clipboard" : "Copy failed";
};
shotOpenBtn.onclick = () => { if (currentShotPath) void invoke("open_file", { path: currentShotPath }); };
shotFolderBtn.onclick = () => void invoke("open_folder");
shot4xBtn.onclick = async () => {
  if (!currentShotPath) return;
  shot4xBtn.disabled = true;
  try {
    const out = await invoke<string>("render_4x", { path: currentShotPath });
    shotTitle.textContent = `Saved 4x render: ${out.split("\\").pop()}`;
  } catch (error) {
    shotTitle.textContent = `Render 4x error: ${error}`;
  }
  shot4xBtn.disabled = false;
};

// ---------------- Recording Controls ----------------
startBtn.onclick = async () => {
  startBtn.disabled = true;
  try {
    const [path, canPause] = await invoke<[string, boolean]>("start", {
      fps: Number(fpsEl.value),
      quality: qualityEl.value,
      target: targetEl.value || "monitor:0",
      showCursor: cursorEl.checked,
      region: selectedRegion,
      micDevice: micEl.value || null,
    });
    activeMs = 0;
    lastTick = Date.now();
    paused = false;
    pauseBtn.textContent = "Pause";
    pauseBtn.style.display = canPause ? "inline-block" : "none";
    dotEl.classList.remove("paused");
    clockEl.textContent = "00:00";
    mbEl.textContent = "0.0 MB";
    timer = window.setInterval(() => void tick(), 500);
    document.body.classList.add("recording");
    statusEl.textContent = `Recording to ${path}`;
  } catch (error) {
    statusEl.textContent = `Error: ${error}`;
  }
  startBtn.disabled = false;
};

pauseBtn.onclick = async () => {
  pauseBtn.disabled = true;
  try {
    paused = await invoke<boolean>("set_paused", { paused: !paused });
    pauseBtn.textContent = paused ? "Resume" : "Pause";
    dotEl.classList.toggle("paused", paused);
  } catch (error) {
    statusEl.textContent = `Pause error: ${error}`;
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
    const [path, frames] = await invoke<[string, number]>("stop");
    document.body.classList.remove("recording");
    const secs = Math.max(activeMs / 1000, 0.1);
    statusEl.textContent = frames > 0
      ? `Saved ${path} | ${frames} frames (${(frames / secs).toFixed(1)} fps avg)`
      : `Saved ${path} (Sharp 4:4:4 BT.709)`;
  } catch (error) {
    document.body.classList.remove("recording");
    statusEl.textContent = `Error: ${error}`;
  }
  stopBtn.disabled = false;
};

shotBtn.onclick = async () => {
  shotBtn.disabled = true;
  try {
    const [path, w, h, size, copied, dataUrl] = await invoke<[string, number, number, number, boolean, string]>(
      "take_screenshot",
      { target: targetEl.value || "monitor:0", region: selectedRegion },
    );
    currentShotPath = path;
    zoomIdx = 0;
    panX = 0;
    panY = 0;
    shotTitle.textContent = copied ? "Screenshot captured & copied" : "Screenshot captured";
    shotMeta.textContent = `${w}×${h} · ${(size / 1024).toFixed(0)} KB · Lossless PNG`;
    shotPathEl.textContent = path;
    shotImg = new Image();
    shotImg.onload = () => {
      document.body.classList.add("viewer-mode");
      void invoke("set_window_mode", { mode: "viewer" }).then(() => {
        setTimeout(drawShot, 50);
      });
    };
    shotImg.src = dataUrl;
  } catch (error) {
    statusEl.textContent = `Screenshot error: ${error}`;
  }
  shotBtn.disabled = false;
};

refreshBtn.onclick = () => void loadDevices();
folderBtn.onclick = () => void invoke("open_folder");

void loadDevices();
