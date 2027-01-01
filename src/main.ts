import { invoke } from "@tauri-apps/api/core";
import { listen } from "@tauri-apps/api/event";

const el = <T extends HTMLElement>(id: string) => document.getElementById(id) as T;

if (window.location.hash === "#region") {
  document.body.classList.add("region-mode");
  const overlay = el("region-overlay");
  const box = el("region-box");
  let sx = 0;
  let sy = 0;
  let dragging = false;

  window.addEventListener("keydown", (e) => {
    if (e.key === "Escape") void invoke("cancel_region");
  });
  overlay.addEventListener("mousedown", (e) => {
    dragging = true;
    sx = e.screenX;
    sy = e.screenY;
    box.style.display = "block";
    box.style.left = `${e.clientX}px`;
    box.style.top = `${e.clientY}px`;
    box.style.width = "0px";
    box.style.height = "0px";
  });
  overlay.addEventListener("mousemove", (e) => {
    if (!dragging) return;
    const x = Math.min(e.clientX, sx);
    const y = Math.min(e.clientY, sy);
    box.style.left = `${x}px`;
    box.style.top = `${y}px`;
    box.style.width = `${Math.abs(e.clientX - sx)}px`;
    box.style.height = `${Math.abs(e.clientY - sy)}px`;
  });
  overlay.addEventListener("mouseup", (e) => {
    if (!dragging) return;
    dragging = false;
    const scale = window.devicePixelRatio || 1;
    const x = Math.round(Math.min(sx, e.screenX) * scale);
    const y = Math.round(Math.min(sy, e.screenY) * scale);
    const w = Math.round(Math.abs(e.screenX - sx) * scale);
    const h = Math.round(Math.abs(e.screenY - sy) * scale);
    if (w >= 32 && h >= 32) {
      void invoke("set_region", { x, y, w, h });
    } else {
      void invoke("cancel_region");
    }
  });
} else {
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
      // ignore transient stat error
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

  void listen<[number, number, number, number]>("region-selected", (event) => {
    const [x, y, w, h] = event.payload;
    selectedRegion = [x, y, w, h];
    regionLabel.textContent = `${w}×${h} at (${x}, ${y})`;
    clearRegionBtn.style.display = "inline-block";
  });

  pickRegionBtn.onclick = () => void invoke("open_region_picker");
  clearRegionBtn.onclick = () => {
    selectedRegion = null;
    regionLabel.textContent = "Full screen";
    clearRegionBtn.style.display = "none";
  };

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
      const [path, size] = await invoke<[string, number]>("take_screenshot", {
        target: targetEl.value || "monitor:0",
        region: selectedRegion,
      });
      statusEl.textContent = `Screenshot saved: ${path} (${(size / 1024).toFixed(0)} KB)`;
    } catch (error) {
      statusEl.textContent = `Screenshot error: ${error}`;
    }
    shotBtn.disabled = false;
  };

  refreshBtn.onclick = () => void loadDevices();
  folderBtn.onclick = () => void invoke("open_folder");

  void loadDevices();
}
