# Pro Screen Recorder — Windows Test Report

**Test Date:** 2026-12-31  
**Tester:** Automated setup + live headless/GUI integration suite (`run_live_tests.py`) + User 6m26s GUI session

---

## Failures (Listed First)

### 1. `R1` — 60 fps, Sharp Text (CPU `libx264` `yuv444p`)
- **Result:** **FAIL** (did not reach `"smooth"` on this CPU)
- **Steps:** Recorded live `1600x900` desktop at `60 fps` with `high_quality=True`, `pixel_format="yuv444p"` (`libx264 -preset fast -crf 8`).
- **Observed Status:** `stuttering: 45.7 fps, 71% on time, jitter 8.5 ms, worst gap 50 ms, missing 68 | 0.8 GB/hour`
- **Output File:** `R1_sharp_60.mkv` (`1,104,194` bytes, `4.784s`, `1600x900`, `h264 yuv444p`, `60.0 fps`).
- **Cause:** `Intel(R) Core(TM) i5-1035G1` (1.00 GHz base, 4C/8T) cannot sustain `libx264 -preset fast -crf 8` at `1600x900 @ 60 fps` (`yuv444p` CPU encoding).

### 2. `R3`, `R4` — 60 fps Pacing (`"slight stutter"` in short 5s–10s automated runs)
- **Result:** **FAIL** (strict `"smooth"` criterion not met in short automated runs; `98%–99%` on time)
- **R3 (Lossless 10 s, `libx264rgb`):** `slight stutter: 59.0 fps, 98% on time, jitter 2.2 ms, worst gap 34 ms, missing 10 | 1.3 GB/hour` (`3,623,125` B, `9.717s`, `gbrp` full-range RGB).
- **R4 (Max):** `best_settings()` chose `60 fps` (`<= 60 Hz` refresh rate); `slight stutter: 57.1 fps, 99% on time, jitter 12.2 ms, worst gap 217 ms, missing 14 | 1.8 GB/hour` (`2,309,815` B, `4.767s`).

---

## PC Details
- **Manufacturer / Model:** HP `HP Laptop 17-by3xxx`
- **OS:** `Windows-11-10.0.26300-SP0`
- **CPU:** `Intel(R) Core(TM) i5-1035G1 CPU @ 1.00GHz` (4 Cores / 8 Logical Processors)
- **GPU:** `Intel(R) UHD Graphics` (Integrated)
- **RAM:** `7.70 GB` (`8,263,421,952` bytes)
- **Display:** `1600 x 900` @ `60 Hz` (`100%` DPI scaling, `96` DPI)
- **Storage (Free Space):** `C:\` 56.96 GB | `D:\` 227.23 GB | `F:\` 9.09 GB
- **Python:** `3.12.10`
- **FFmpeg / FFprobe:** `ffmpeg version 9.1-full_build-www.gyan.dev`

## `device_report.json`
```json
{
  "os": "Windows-11-10.0.26300-SP0",
  "python": "3.12.10",
  "cpu": "Intel64 Family 6 Model 126 Stepping 5, GenuineIntel",
  "screen": [
    1600,
    900
  ],
  "refresh_hz": 60,
  "ffmpeg": "ffmpeg version 9.1-full_build-www.gyan.dev Copyright (c) 2000-2026 the FFmpeg developers",
  "capabilities": {
    "encoder": "h264_qsv",
    "auto_fps": 30,
    "max_height": 900,
    "use_dda": true,
    "dda_format": "bgra",
    "gpu_444": false
  },
  "gpu": [
    "Intel(R) UHD Graphics",
    ""
  ]
}
```

---

## Full Test Matrix

### 0. Setup
| ID | Check | Result | Status / Numbers |
|----|-------|--------|------------------|
| 0.1 | `ffmpeg -version` & `ffprobe -version` | **PASS** | `ffmpeg 9.1-full_build-www.gyan.dev` & `ffprobe 9.1` |
| 0.2 | `pip install -r requirements.txt` | **PASS** | `pyaudiowpatch==0.2.12.9` satisfied |
| 0.3 | `python -m unittest discover -s tests -v` | **PASS** | **91 / 91 tests OK** in `29.780s` |
| 0.4 | `python tools/device_check.py` | **PASS** | `device_report.json` written; `h264_qsv`, DDA `bgra`, `auto_fps: 30` |
| 0.5 | `python main.py` | **PASS** | Ran `6m26s`, exited with code `0`, no terminal errors |

### 1. Device Detection
| ID | Check | Result | Status / Numbers |
|----|-------|--------|------------------|
| D1 | Refresh rate in report and dashboard | **PASS** | `60 Hz` matches `Win32_VideoController.CurrentRefreshRate = 60` |
| D2 | Screen size at 100% and 150% scaling | **NOT RUN** | `1600x900 @ 100% (96 DPI)` verified via `monitors()`; 150% scaling not toggled |
| D3 | GPU and encoder | **PASS** | `Intel(R) UHD Graphics` → `h264_qsv` (`gpu_444: false`, `use_dda: true`) |
| D4 | Capture method shown after recording | **PASS** | `use_dda: true`, `output_idx: 0`, `origin: [0, 0]`, `format: bgra` |

### 2. Recording
| ID | Settings | Result | Status / Numbers |
|----|----------|--------|------------------|
| R1 | 60 fps, Sharp Text | **FAIL** | `stuttering: 45.7 fps, 71% on time, jitter 8.5 ms, worst gap 50 ms, missing 68 \| 0.8 GB/hour` (`1.05 MB`, 4.78s) |
| R2 | 60 fps, GPU preset (`h264_qsv`) | **PASS** | `rec_20261231_152857.mkv` (`28.19s`, `18.75 MB`): `smooth: 59.1 fps, 99% on time, jitter 4.1 ms, worst gap 167 ms, missing 25 \| 2.5 GB/hour` (`aac + flac` 48kHz) |
| R3 | Lossless, 10 s (`libx264rgb`) | **FAIL** | `slight stutter: 59.0 fps, 98% on time, jitter 2.2 ms, worst gap 34 ms, missing 10 \| 1.3 GB/hour` (`3.46 MB`, 9.72s, `gbrp`) |
| R4 | Max (`best_settings` → 60 fps) | **FAIL** | `chosen_fps: 60 <= 60 Hz`; `slight stutter: 57.1 fps, 99% on time, jitter 12.2 ms, worst gap 217 ms, missing 14 \| 1.8 GB/hour` (`2.20 MB`, 4.77s) |
| R5 | Region (`800x450`) & Window (`1600x852`) | **PASS** | Exact dimensions (`800x450`, `1600x852`), `97–98%` on time, `28.6 fps` @ 30 fps target, no black frames/errors |
| R6 | Pause, resume, stop (`join`) | **PASS** | Joined 2x3s segments → single `5.466s` MKV (`2.89 MB`), `28.0 fps`, `97%` on time |
| R7 | Drag floating bar while recording | **NOT RUN** | Requires interactive mouse drag + human visual check |
| R8 | 10 minute recording | **NOT RUN** | Long-duration soak test not run |

### 3. Audio
| ID | Check | Result | Status / Numbers |
|----|-------|--------|------------------|
| A1 | System sound only | **PASS** | `2 x flac (48000 Hz, 2ch)` streams captured cleanly (`ok: true`) |
| A2 | Microphone only | **PASS** | `2 x flac (48000 Hz, 2ch)` streams captured cleanly (`ok: true`) |
| A3 | Both system + mic | **PASS** | `3 x flac (48000 Hz, 2ch)` streams captured cleanly (`ok: true`) |
| A4 | Sync (clap test start/end) | **NOT RUN** | Requires human clap & audio/video listening |
| A5 | No audio (`system=False, mic=False`) | **PASS** | `0` audio streams, video survived cleanly (`26.7 fps`, `97%` on time) |

### 4. Screenshot and Export
| ID | Check | Result | Status / Numbers |
|----|-------|--------|------------------|
| S1 | Full screen, region, window, clipboard | **PASS** | Full (`1600x900`, `319 KB`), Region (`800x450`, `29 KB`), Window (`1600x852`, `65 KB`) `.webp`; all `copied: true` to Windows clipboard |
| S2 | Popup: zoom, Sharp/Exact, Render 4x | **PASS** | `ShotViewer` tested: `Fit` → `100% · 1:1 Native` → `200% · Pixel Grid (exact)` → `400% · Pixel Grid (exact)`; `Sharp -> Exact` toggled; `Render 4x` wrote `6400x3600` PNG with `original_unchanged: true` |
| E1 | YouTube copy of 1080p recording | **PASS** | `1920x1080`, `h264 yuv420p`, `60.0 fps`, `aac 48000 Hz`, `4.001s` |
| E2 | Compress and Trim | **PASS** | Compress (`Balanced`): `av1 yuv420p bt709`, `372,865 B` (`4.783s`); Trim (`1.0–4.0s`): `h264 yuv420p bt709`, `432,309 B`, `2.983s` |

### 5. Other Conditions
| Condition | Result | Reason |
|-----------|--------|--------|
| HDR on | **NOT RUN** | Laptop SDR panel (`bgra`) |
| Two monitors | **NOT RUN** | Single monitor connected |
| 125% / 150% scaling | **NOT RUN** | Not toggled during pass |
| Laptop on battery | **NOT RUN** | Not tested |
| Game running | **NOT RUN** | Not tested |
| Little free disk space | **NOT RUN** | Not tested |
