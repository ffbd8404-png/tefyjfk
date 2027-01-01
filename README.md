# Pro Screen Recorder
Run: `pip install -r requirements.txt`, then `python main.py` (needs FFmpeg 6+).

- Screenshot: `.png` (send this one), `_2x.png` (for zooming), `.webp` (small).
- Recording: original `.mkv`, plus `_optimized.mkv` when it is smaller and SSIM is at least 0.99.
- YouTube copy: run it on the original, not the optimized file.
