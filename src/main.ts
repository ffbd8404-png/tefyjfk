import { invoke } from "@tauri-apps/api/core";

const el = <T extends HTMLElement>(id: string) => document.getElementById(id) as T;
const targetEl = el<HTMLSelectElement>("target");
const fpsEl = el<HTMLSelectElement>("fps");
const qualityEl = el<HTMLSelectElement>("quality");
const cursorEl = el<HTMLInputElement>("cursor");
const startBtn = el<HTMLButtonElement>("start");
const refreshBtn = el<HTMLButtonElement>("refresh");
const folderBtn = el<HTMLButtonElement>("folder");
const pauseBtn = el<HTMLButtonElement>("pause");
const stopBtn = el<HTMLButtonElement>("stop");
const statusEl = el("status");
const clockEl = el("clock");
const dotEl = el("dot");

let activeMs = 0;
let lastTick = 0;
let timer: number | undefined;
let paused = false;

function formatTime(ms: number): string {
  const s = Math.floor(ms / 1000);
  return [Math.floor(s / 60), s % 60].map((n) => String(n).padStart(2, "0")).join(":");
}

function tick(): void {
  const now = Date.now();
  if (!paused) activeMs += now - lastTick;
  lastTick = now;
  clockEl.textContent = formatTime(activeMs);
}

async function loadTargets(): Promise<void> {
  const prev = targetEl.value;
  try {
    const list = await invoke<[string, string][]>("list_targets");
    targetEl.innerHTML = "";
    for (const [id, label] of list) {
      const opt = document.createElement("option");
      opt.value = id;
      opt.textContent = label;
      targetEl.appendChild(opt);
    }
    if (prev && list.some(([id]) => id === prev)) targetEl.value = prev;
  } catch (error) {
    statusEl.textContent = `Could not list displays/windows: ${error}`;
  }
}

startBtn.onclick = async () => {
  startBtn.disabled = true;
  try {
    const path = await invoke<string>("start", {
      fps: Number(fpsEl.value),
      quality: qualityEl.value,
      target: targetEl.value || "monitor:0",
      showCursor: cursorEl.checked,
    });
    activeMs = 0;
    lastTick = Date.now();
    paused = false;
    pauseBtn.textContent = "Pause";
    dotEl.classList.remove("paused");
    clockEl.textContent = "00:00";
    timer = window.setInterval(tick, 250);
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

refreshBtn.onclick = () => void loadTargets();
folderBtn.onclick = () => void invoke("open_folder");

void loadTargets();
