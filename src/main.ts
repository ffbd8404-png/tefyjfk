import { invoke } from "@tauri-apps/api/core";

const el = <T extends HTMLElement>(id: string) => document.getElementById(id) as T;
const button = el<HTMLButtonElement>("toggle");
const fps = el<HTMLSelectElement>("fps");
const status = el("status");
const clock = el("clock");

let started = 0;
let timer: number | undefined;

function tick(): void {
  const s = Math.floor((Date.now() - started) / 1000);
  clock.textContent = [Math.floor(s / 60), s % 60].map((n) => String(n).padStart(2, "0")).join(":");
}

button.onclick = async () => {
  button.disabled = true;
  try {
    if (timer === undefined) {
      const path = await invoke<string>("start", { fps: Number(fps.value) });
      started = Date.now();
      tick();
      timer = window.setInterval(tick, 250);
      status.textContent = `Recording to ${path}`;
    } else {
      const seconds = (Date.now() - started) / 1000;
      window.clearInterval(timer);
      timer = undefined;
      const [path, frames] = await invoke<[string, number]>("stop");
      status.textContent =
        `Saved ${path} | ${frames} frames, ${(frames / seconds).toFixed(1)} per second`;
    }
  } catch (error) {
    status.textContent = `Error: ${error}`;
  }
  button.textContent = timer === undefined ? "Start recording" : "Stop";
  fps.disabled = timer !== undefined;
  button.disabled = false;
};
