//! Screen capture backend:
//! - `sharp444` (monitors, when `ffmpeg` is in PATH): `ddagrab` -> `hwdownload,format=bgra,format=yuv444p` + `BT.709`.
//! - `standard` / `high` / `ultra` (or windows / no FFmpeg): `windows-capture` GPU hardware encoder.

use std::io::Write;
use std::os::windows::process::CommandExt;
use std::path::{Path, PathBuf};
use std::process::{Child, Command, Stdio};
use std::sync::atomic::{AtomicBool, AtomicU64, Ordering};
use std::sync::Arc;
use std::time::Duration;

use windows_capture::capture::{CaptureControl, Context, GraphicsCaptureApiHandler};
use windows_capture::encoder::{
    AudioSettingsBuilder, ContainerSettingsBuilder, VideoEncoder, VideoSettingsBuilder,
};
use windows_capture::frame::Frame;
use windows_capture::graphics_capture_api::InternalCaptureControl;
use windows_capture::monitor::Monitor;
use windows_capture::settings::{
    ColorFormat, CursorCaptureSettings, DirtyRegionSettings, DrawBorderSettings,
    MinimumUpdateIntervalSettings, SecondaryWindowSettings, Settings,
};
use windows_capture::window::Window;

type Error = Box<dyn std::error::Error + Send + Sync>;
const CREATE_NO_WINDOW: u32 = 0x0800_0000;

#[derive(Clone)]
pub struct Options {
    width: u32,
    height: u32,
    fps: u32,
    bitrate: u32,
    path: PathBuf,
    frames: Arc<AtomicU64>,
    paused: Arc<AtomicBool>,
}

pub struct Handler {
    encoder: Option<VideoEncoder>,
    frames: Arc<AtomicU64>,
    paused: Arc<AtomicBool>,
}

impl GraphicsCaptureApiHandler for Handler {
    type Flags = Options;
    type Error = Error;

    fn new(ctx: Context<Options>) -> Result<Self, Error> {
        let o = ctx.flags;
        let encoder = VideoEncoder::new(
            VideoSettingsBuilder::new(o.width, o.height).frame_rate(o.fps).bitrate(o.bitrate),
            AudioSettingsBuilder::default().disabled(true),
            ContainerSettingsBuilder::default(),
            &o.path,
        )?;
        Ok(Self { encoder: Some(encoder), frames: o.frames, paused: o.paused })
    }

    fn on_frame_arrived(
        &mut self,
        frame: &mut Frame,
        _control: InternalCaptureControl,
    ) -> Result<(), Error> {
        if self.paused.load(Ordering::Relaxed) {
            return Ok(());
        }
        if let Some(encoder) = self.encoder.as_mut() {
            encoder.send_frame(frame)?;
            self.frames.fetch_add(1, Ordering::Relaxed);
        }
        Ok(())
    }
}

pub fn to_base64(bytes: &[u8]) -> String {
    const TABLE: &[u8; 64] = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    let mut out = String::with_capacity((bytes.len() + 2) / 3 * 4);
    for chunk in bytes.chunks(3) {
        let b0 = chunk[0] as u32;
        let b1 = if chunk.len() > 1 { chunk[1] as u32 } else { 0 };
        let b2 = if chunk.len() > 2 { chunk[2] as u32 } else { 0 };
        let n = (b0 << 16) | (b1 << 8) | b2;
        out.push(TABLE[((n >> 18) & 63) as usize] as char);
        out.push(TABLE[((n >> 12) & 63) as usize] as char);
        out.push(if chunk.len() > 1 { TABLE[((n >> 6) & 63) as usize] as char } else { '=' });
        out.push(if chunk.len() > 2 { TABLE[(n & 63) as usize] as char } else { '=' });
    }
    out
}

/// Lists available monitors and visible application windows as `(id, label)`.
pub fn list_targets() -> Vec<(String, String)> {
    let mut targets = Vec::new();
    if let Ok(monitors) = Monitor::enumerate() {
        for (idx, m) in monitors.iter().enumerate() {
            let w = m.width().unwrap_or(0);
            let h = m.height().unwrap_or(0);
            let tag = if idx == 0 { "Primary Display" } else { "Display" };
            targets.push((format!("monitor:{idx}"), format!("{tag} {} ({w}x{h})", idx + 1)));
        }
    }
    if targets.is_empty() {
        targets.push(("monitor:0".into(), "Primary Display".into()));
    }
    if let Ok(windows) = Window::enumerate() {
        for w in windows {
            let title = w.title().unwrap_or_default();
            let trimmed = title.trim();
            if trimmed.is_empty() || trimmed == "Pro Recorder" {
                continue;
            }
            let width = w.width().unwrap_or(0);
            let height = w.height().unwrap_or(0);
            if width < 64 || height < 64 {
                continue;
            }
            targets.push((format!("window:{trimmed}"), format!("Window: {trimmed} ({width}x{height})")));
        }
    }
    targets
}

/// Lists DirectShow audio input devices (microphones) detected by FFmpeg.
pub fn list_mics() -> Vec<String> {
    let out = Command::new("ffmpeg")
        .args(["-hide_banner", "-list_devices", "true", "-f", "dshow", "-i", "dummy"])
        .creation_flags(CREATE_NO_WINDOW)
        .output();
    let Ok(output) = out else {
        return Vec::new();
    };
    let text = String::from_utf8_lossy(&output.stderr);
    let mut mics = Vec::new();
    for line in text.lines() {
        if !line.contains("(audio)") {
            continue;
        }
        if let Some(start) = line.find('"') {
            if let Some(end) = line[start + 1..].find('"') {
                mics.push(line[start + 1..start + 1 + end].to_string());
            }
        }
    }
    mics
}

fn ffmpeg_available() -> bool {
    Command::new("ffmpeg")
        .arg("-version")
        .creation_flags(CREATE_NO_WINDOW)
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .status()
        .map(|s| s.success())
        .unwrap_or(false)
}

pub fn copy_image_to_clipboard(path: &Path) -> bool {
    let escaped = path.display().to_string().replace('\'', "''");
    let script = format!(
        "Add-Type -A System.Windows.Forms,System.Drawing;\
        $i=[Drawing.Image]::FromFile('{escaped}');\
        [Windows.Forms.Clipboard]::SetImage($i);$i.Dispose()"
    );
    Command::new("powershell")
        .args(["-NoProfile", "-STA", "-Command", &script])
        .creation_flags(CREATE_NO_WINDOW)
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .status()
        .map(|s| s.success())
        .unwrap_or(false)
}

pub fn take_screenshot(
    path: &PathBuf,
    output_idx: usize,
    region: Option<(u32, u32, u32, u32)>,
) -> Result<(u32, u32, bool, String), String> {
    let graph = if let Some((x, y, w, h)) = region {
        let ew = (w & !1).max(2);
        let eh = (h & !1).max(2);
        format!(
            "ddagrab=output_idx={output_idx}:framerate=30:video_size={ew}x{eh}:offset_x={x}:offset_y={y}:draw_mouse=1:output_fmt=bgra:allow_fallback=0"
        )
    } else {
        format!(
            "ddagrab=output_idx={output_idx}:framerate=30:draw_mouse=1:output_fmt=bgra:allow_fallback=0"
        )
    };
    let out = Command::new("ffmpeg")
        .args([
            "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", &graph,
            "-vf", "hwdownload,format=bgra",
            "-frames:v", "1", "-pix_fmt", "rgb24", "-y",
        ])
        .arg(path)
        .creation_flags(CREATE_NO_WINDOW)
        .output()
        .map_err(|e| format!("FFmpeg not available for screenshot: {e}"))?;
    if !out.status.success() {
        return Err(String::from_utf8_lossy(&out.stderr).trim().to_string());
    }
    let copied = copy_image_to_clipboard(path);
    let bytes = std::fs::read(path).map_err(|e| e.to_string())?;
    let (w, h) = png_dimensions(&bytes).unwrap_or((0, 0));
    let data_url = format!("data:image/png;base64,{}", to_base64(&bytes));
    Ok((w, h, copied, data_url))
}

pub fn capture_preview_data_url(output_idx: usize) -> Result<(u32, u32, String), String> {
    let temp = std::env::temp_dir().join(format!("pro_rec_preview_{}.png", std::process::id()));
    let graph = format!(
        "ddagrab=output_idx={output_idx}:framerate=30:draw_mouse=0:output_fmt=bgra:allow_fallback=0"
    );
    let out = Command::new("ffmpeg")
        .args([
            "-hide_banner", "-loglevel", "error",
            "-f", "lavfi", "-i", &graph,
            "-vf", "hwdownload,format=bgra",
            "-frames:v", "1", "-pix_fmt", "rgb24", "-y",
        ])
        .arg(&temp)
        .creation_flags(CREATE_NO_WINDOW)
        .output()
        .map_err(|e| format!("FFmpeg error: {e}"))?;
    if !out.status.success() {
        return Err(String::from_utf8_lossy(&out.stderr).trim().to_string());
    }
    let bytes = std::fs::read(&temp).map_err(|e| e.to_string())?;
    let _ = std::fs::remove_file(&temp);
    let (w, h) = png_dimensions(&bytes).unwrap_or((1600, 900));
    Ok((w, h, format!("data:image/png;base64,{}", to_base64(&bytes))))
}

pub fn render_4x_png(source: &Path) -> Result<PathBuf, String> {
    let stem = source.file_stem().and_then(|s| s.to_str()).unwrap_or("shot");
    let target = source.with_file_name(format!("{stem}_4x.png"));
    let out = Command::new("ffmpeg")
        .args(["-hide_banner", "-loglevel", "error", "-i"])
        .arg(source)
        .args(["-vf", "scale=iw*4:ih*4:flags=neighbor", "-frames:v", "1", "-pix_fmt", "rgb24", "-y"])
        .arg(&target)
        .creation_flags(CREATE_NO_WINDOW)
        .output()
        .map_err(|e| format!("FFmpeg error: {e}"))?;
    if !out.status.success() {
        return Err(String::from_utf8_lossy(&out.stderr).trim().to_string());
    }
    Ok(target)
}

fn png_dimensions(bytes: &[u8]) -> Option<(u32, u32)> {
    if bytes.len() < 24 || &bytes[0..8] != b"\x89PNG\r\n\x1a\n" {
        return None;
    }
    let w = u32::from_be_bytes(bytes[16..20].try_into().ok()?);
    let h = u32::from_be_bytes(bytes[20..24].try_into().ok()?);
    Some((w, h))
}

fn start_ffmpeg_ddagrab(
    path: &PathBuf,
    output_idx: usize,
    fps: u32,
    show_cursor: bool,
    region: Option<(u32, u32, u32, u32)>,
    mic_device: Option<&str>,
) -> Result<Child, String> {
    let graph = if let Some((x, y, w, h)) = region {
        let ew = (w & !1).max(2);
        let eh = (h & !1).max(2);
        format!(
            "ddagrab=output_idx={output_idx}:framerate={fps}:video_size={ew}x{eh}:offset_x={x}:offset_y={y}:draw_mouse={}:output_fmt=bgra:allow_fallback=0",
            u8::from(show_cursor)
        )
    } else {
        format!(
            "ddagrab=output_idx={output_idx}:framerate={fps}:draw_mouse={}:output_fmt=bgra:allow_fallback=0",
            u8::from(show_cursor)
        )
    };
    let vf = "hwdownload,format=bgra,format=yuv444p,setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709:range=tv";
    let preset = if fps <= 30 { "fast" } else { "veryfast" };

    let mut cmd = Command::new("ffmpeg");
    cmd.args(["-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", &graph]);
    if let Some(mic) = mic_device {
        let input = format!("audio={mic}");
        cmd.args(["-f", "dshow", "-i", &input]);
    }
    cmd.args([
        "-vf", vf,
        "-c:v", "libx264", "-preset", preset, "-crf", "10",
        "-x264-params", "no-deblock=1:aq-mode=2:colorprim=bt709:transfer=bt709:colormatrix=bt709",
        "-colorspace", "bt709", "-color_primaries", "bt709",
        "-color_trc", "bt709", "-color_range", "tv",
        "-pix_fmt", "yuv444p",
    ]);
    if mic_device.is_some() {
        cmd.args(["-c:a", "aac", "-b:a", "192k", "-ar", "48000"]);
    }
    cmd.args(["-movflags", "+faststart", "-y"])
        .arg(path)
        .creation_flags(CREATE_NO_WINDOW)
        .stdin(Stdio::piped())
        .stdout(Stdio::null())
        .stderr(Stdio::null());

    cmd.spawn().map_err(|e| format!("Failed to start ffmpeg: {e}"))
}

fn compute_bitrate(width: u32, height: u32, fps: u32, quality: &str) -> u32 {
    let pixels_per_sec = u64::from(width) * u64::from(height) * u64::from(fps);
    let (divisor, min_bps, max_bps) = match quality {
        "ultra" => (2, 25_000_000_u64, 80_000_000_u64),
        "high" | "sharp444" => (3, 15_000_000_u64, 65_000_000_u64),
        _ => (8, 6_000_000_u64, 40_000_000_u64),
    };
    (pixels_per_sec / divisor).clamp(min_bps, max_bps) as u32
}

enum Backend {
    Wgc {
        control: CaptureControl<Handler, Error>,
        frames: Arc<AtomicU64>,
        paused: Arc<AtomicBool>,
    },
    Ffmpeg {
        child: Child,
    },
}

/// A running recording of a monitor or window.
pub struct Recording {
    backend: Backend,
    pub path: PathBuf,
}

impl Recording {
    pub fn start(
        path: PathBuf,
        fps: u32,
        quality: &str,
        target: &str,
        show_cursor: bool,
        region: Option<(u32, u32, u32, u32)>,
        mic_device: Option<&str>,
    ) -> Result<Self, String> {
        let fps = fps.clamp(24, 360);

        if (quality == "sharp444" || region.is_some() || mic_device.is_some())
            && !target.starts_with("window:")
            && ffmpeg_available()
        {
            let idx: usize = target.strip_prefix("monitor:").and_then(|s| s.parse().ok()).unwrap_or(0);
            let child = start_ffmpeg_ddagrab(&path, idx, fps, show_cursor, region, mic_device)?;
            return Ok(Self { backend: Backend::Ffmpeg { child }, path });
        }

        let cursor = if show_cursor {
            CursorCaptureSettings::WithCursor
        } else {
            CursorCaptureSettings::WithoutCursor
        };
        let interval = MinimumUpdateIntervalSettings::Custom(Duration::from_secs_f64(1.0 / f64::from(fps)));
        let frames = Arc::new(AtomicU64::new(0));
        let paused = Arc::new(AtomicBool::new(false));

        if let Some(title) = target.strip_prefix("window:") {
            let win = Window::enumerate()
                .map_err(|e| e.to_string())?
                .into_iter()
                .find(|w| w.title().unwrap_or_default().trim() == title)
                .ok_or_else(|| format!("Window not found: {title}"))?;
            let width = (win.width().map_err(|e| e.to_string())?.max(2) as u32) & !1;
            let height = (win.height().map_err(|e| e.to_string())?.max(2) as u32) & !1;
            let bitrate = compute_bitrate(width, height, fps, quality);
            let options = Options {
                width, height, fps, bitrate, path: path.clone(),
                frames: frames.clone(), paused: paused.clone(),
            };
            let settings = Settings::new(
                win, cursor, DrawBorderSettings::Default, SecondaryWindowSettings::Default,
                interval, DirtyRegionSettings::Default, ColorFormat::Bgra8, options,
            );
            let control = Handler::start_free_threaded(settings).map_err(|e| e.to_string())?;
            return Ok(Self { backend: Backend::Wgc { control, frames, paused }, path });
        }

        let idx: usize = target.strip_prefix("monitor:").and_then(|s| s.parse().ok()).unwrap_or(0);
        let monitors = Monitor::enumerate().map_err(|e| e.to_string())?;
        let monitor = monitors.into_iter().nth(idx)
            .or_else(|| Monitor::primary().ok())
            .ok_or_else(|| "No monitor found.".to_string())?;
        let width = (monitor.width().map_err(|e| e.to_string())? & !1).max(2);
        let height = (monitor.height().map_err(|e| e.to_string())? & !1).max(2);
        let bitrate = compute_bitrate(width, height, fps, quality);
        let options = Options {
            width, height, fps, bitrate, path: path.clone(),
            frames: frames.clone(), paused: paused.clone(),
        };
        let settings = Settings::new(
            monitor, cursor, DrawBorderSettings::Default, SecondaryWindowSettings::Default,
            interval, DirtyRegionSettings::Default, ColorFormat::Bgra8, options,
        );
        let control = Handler::start_free_threaded(settings).map_err(|e| e.to_string())?;
        Ok(Self { backend: Backend::Wgc { control, frames, paused }, path })
    }

    pub fn set_paused(&self, paused: bool) {
        if let Backend::Wgc { paused: flag, .. } = &self.backend {
            flag.store(paused, Ordering::Relaxed);
        }
    }

    pub fn supports_pause(&self) -> bool {
        matches!(self.backend, Backend::Wgc { .. })
    }

    pub fn file_size(&self) -> u64 {
        std::fs::metadata(&self.path).map(|m| m.len()).unwrap_or(0)
    }

    /// Stops capture, finishes the MP4 and returns the number of frames written.
    pub fn stop(self) -> Result<u64, String> {
        match self.backend {
            Backend::Wgc { control, frames, .. } => {
                let handler = control.callback();
                control.stop().map_err(|e| e.to_string())?;
                let encoder = handler.lock().encoder.take();
                if let Some(encoder) = encoder {
                    encoder.finish().map_err(|e| e.to_string())?;
                }
                Ok(frames.load(Ordering::Relaxed))
            }
            Backend::Ffmpeg { mut child } => {
                if let Some(mut stdin) = child.stdin.take() {
                    let _ = stdin.write_all(b"q\n");
                    let _ = stdin.flush();
                }
                let _ = child.wait();
                Ok(0)
            }
        }
    }
}
