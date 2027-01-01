# Pro Screen Recorder: Windows test plan (for the testing agent)

## Rules
- Test only. Do not change source code during this pass.
- Never mark a test PASS without running it. Use PASS, FAIL or NOT RUN (with the reason).
- Sound, lip sync, sharpness and dragging need a human to look and listen. Ask the user.
- Run the whole plan on each PC separately.

## 0. Setup (run in the project folder)
1. Install a current FFmpeg build and check `ffmpeg -version` and `ffprobe -version`.
2. `pip install -r requirements.txt`
3. `python -m unittest discover -s tests` (all tests should pass)
4. `python tools/device_check.py` (keep `device_report.json`)
5. `python main.py` from a terminal, and keep the terminal output.

## 1. Device detection
| ID | Check | Pass when |
|----|-------|-----------|
| D1 | Refresh rate in report and dashboard | matches Windows Advanced display settings |
| D2 | Screen size in report | equals the native resolution at 100% and 150% scaling |
| D3 | GPU and encoder | the chosen encoder suits the GPU (NVIDIA, AMD, Intel or CPU) |
| D4 | Capture method shown after recording | DDA, or GDI with a stated reason |

## 2. Recording (30 s each, scroll text and move the mouse fast)
Copy the full two-line status after every run.
| ID | Settings | Pass when |
|----|----------|-----------|
| R1 | 60 fps, Sharp Text | "smooth", text readable at 100% zoom |
| R2 | 60 fps, GPU preset | "smooth" |
| R3 | Lossless, 10 s | plays; colors match the screen |
| R4 | Max | chosen fps is not above the refresh rate; "smooth" |
| R5 | Region, then Window | correct area, no black frames |
| R6 | Pause, resume, stop | one file, no frozen or missing part |
| R7 | Drag the floating bar while recording | it moves and is absent from the video |
| R8 | 10 minute recording | no crash; sound still in sync at the end |

For R1 and R4 also note peak CPU %, GPU % and RAM from Task Manager, and file size.

## 3. Audio (ask the user to listen)
- A1 system sound only, A2 microphone only, A3 both.
- A4 sync: clap on camera or play a clap video at the start and end. Note early or late, and by about how much.
- A5 no audio device, or unplug the microphone while recording: video must survive.

## 4. Screenshot and export
- S1 full screen, region and window screenshots; clipboard paste works.
- S2 popup: zoom, Sharp/Exact, Render 4x (a new file appears, original unchanged).
- E1 YouTube copy of a 1080p recording: check resolution, sound, colored text edges.
- E2 Compress and Trim: output plays and the duration is right.

## 5. Other conditions (mark NOT RUN if unavailable)
HDR on, two monitors, 125%/150% scaling, laptop on battery, a game running, little free disk space.

## Report format
Save `TEST_REPORT.md` with: PC details, `device_report.json`, one row per ID
(result, status text, numbers), and for each FAIL the exact steps, the full error
text and a screenshot. List the failures first.
