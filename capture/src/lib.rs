//! Screen capture & export backend:
//! - Monitors (`ddagrab` via `ffmpeg` when available for Sharp 4:4:4 / Lossless / Brightness-Contrast / Region / Mic).
//! - Windows & GPU fallback (`windows-capture` hardware encoder).
//! - Screenshots (lossless PNG + clipboard + 4x render) and Exports (Trim, Compress, YouTube copy).

mod audio;

use audio::AudioSession;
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

/// Lists displays `(id, label)` and windows `(id, label)`.
pub fn list_displays_and_windows() -> (Vec<(String, String)>, Vec<(String, String)>) {
    let mut displays = Vec::new();
    if let Ok(monitors) = Monitor::enumerate() {
        for (idx, m) in monitors.iter().enumerate() {
            let w = m.width().unwrap_or(0);
            let h = m.height().unwrap_or(0);
            let tag = if idx == 0 { "Primary" } else { "Display" };
            displays.push((format!("monitor:{idx}"), format!("{tag} — {w}×{h} ({idx})")));
        }
    }
    if displays.is_empty() {
        displays.push(("monitor:0".into(), "Primary Display".into()));
    }

    let mut windows = Vec::new();
    if let Ok(wins) = Window::enumerate() {
        for w in wins {
            let title = w.title().unwrap_or_default();
            let trimmed = title.trim();
            if trimmed.is_empty() || trimmed == "Pro Screen Recorder" {
                continue;
            }
            let width = w.width().unwrap_or(0);
            let height = w.height().unwrap_or(0);
            if width < 64 || height < 64 {
                continue;
            }
            let short: String = trimmed.chars().take(42).collect();
            let suffix = if trimmed.chars().count() > 42 { "…" } else { "" };
            windows.push((format!("window:{trimmed}"), format!("{short}{suffix} ({width}×{height})")));
        }
    }
    (displays, windows)
}

pub fn list_audio_inputs() -> Vec<String> {
    let out = Command::new("ffmpeg")
        .args(["-hide_banner", "-list_devices", "true", "-f", "dshow", "-i", "dummy"])
        .creation_flags(CREATE_NO_WINDOW)
        .output();
    let Ok(output) = out else {
        return Vec::new();
    };
    let text = String::from_utf8_lossy(&output.stderr);
    let mut devices = Vec::new();
    for line in text.lines() {
        if !line.contains("(audio)") {
            continue;
        }
        if let Some(start) = line.find('"') {
            if let Some(end) = line[start + 1..].find('"') {
                devices.push(line[start + 1..start + 1 + end].to_string());
            }
        }
    }
    devices
}

pub fn ffmpeg_available() -> bool {
    Command::new("ffmpeg")
        .arg("-version")
        .creation_flags(CREATE_NO_WINDOW)
        .stdout(Stdio::null())
        .stderr(Stdio::null())
        .status()
        .map(|s| s.success())
        .unwrap_or(false)
}

pub fn list_media_files(folder: &Path, exts: &[&str]) -> Vec<(String, String, u64)> {
    let mut items = Vec::new();
    if let Ok(entries) = std::fs::read_dir(folder) {
        for entry in entries.flatten() {
            let p = entry.path();
            if !p.is_file() {
                continue;
            }
            let ext = p.extension().and_then(|e| e.to_str()).unwrap_or("").to_lowercase();
            if exts.iter().any(|&e| e == ext) {
                let name = p.file_name().and_then(|n| n.to_str()).unwrap_or("").to_string();
                let size = entry.metadata().map(|m| m.len()).unwrap_or(0);
                let modified = entry.metadata().and_then(|m| m.modified()).ok();
                items.push((modified, p.display().to_string(), name, size));
            }
        }
    }
    items.sort_by(|a, b| b.0.cmp(&a.0));
    items.into_iter().take(20).map(|(_, p, n, s)| (p, n, s)).collect()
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

pub fn load_png_info(path: &Path) -> Result<(u32, u32, u64, String), String> {
    let bytes = std::fs::read(path).map_err(|e| e.to_string())?;
    let size = bytes.len() as u64;
    let (w, h) = png_dimensions(&bytes).unwrap_or((0, 0));
    let data_url = format!("data:image/png;base64,{}", to_base64(&bytes));
    Ok((w, h, size, data_url))
}

pub fn window_region(title: &str) -> Result<(u32, u32, u32, u32), String> {
    let win = Window::enumerate()
        .map_err(|e| e.to_string())?
        .into_iter()
        .find(|w| w.title().unwrap_or_default().trim() == title)
        .ok_or_else(|| format!("Window not found: {title}"))?;
    let r = win.rect().map_err(|e| e.to_string())?;
    let x = r.left.max(0) as u32;
    let y = r.top.max(0) as u32;
    let w = ((r.right - r.left).max(2) as u32) & !1;
    let h = ((r.bottom - r.top).max(2) as u32) & !1;
    Ok((x, y, w, h))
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
        .map_err(|e| format!("FFmpeg not available: {e}"))?;
    if !out.status.success() {
        return Err(String::from_utf8_lossy(&out.stderr).trim().to_string());
    }
    let copied = copy_image_to_clipboard(path);
    let (w, h, _, data_url) = load_png_info(path)?;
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

pub fn trim_video(source: &Path, start_sec: f64, end_sec: f64) -> Result<PathBuf, String> {
    if end_sec <= start_sec {
        return Err("End time must be greater than start time.".into());
    }
    let stem = source.file_stem().and_then(|s| s.to_str()).unwrap_or("clip");
    let target = source.with_file_name(format!("{stem}_trim.mp4"));
    let dur = format!("{:.3}", end_sec - start_sec);
    let st = format!("{start_sec:.3}");
    let out = Command::new("ffmpeg")
        .args(["-hide_banner", "-loglevel", "error", "-ss", &st, "-i"])
        .arg(source)
        .args([
            "-t", &dur, "-c:v", "libx264", "-preset", "medium", "-crf", "16",
            "-pix_fmt", "yuv420p", "-colorspace", "bt709", "-color_primaries", "bt709",
            "-color_trc", "bt709", "-color_range", "tv",
            "-c:a", "aac", "-b:a", "256k", "-ar", "48000", "-movflags", "+faststart", "-y",
        ])
        .arg(&target)
        .creation_flags(CREATE_NO_WINDOW)
        .output()
        .map_err(|e| format!("FFmpeg error: {e}"))?;
    if !out.status.success() {
        return Err(String::from_utf8_lossy(&out.stderr).trim().to_string());
    }
    Ok(target)
}

pub fn compress_video(source: &Path, level: &str) -> Result<PathBuf, String> {
    let (crf, fps_cap, audio_rate) = match level {
        "tiny" => ("34", Some("24"), "96k"),
        "small" => ("28", None, "128k"),
        _ => ("23", None, "160k"),
    };
    let stem = source.file_stem().and_then(|s| s.to_str()).unwrap_or("clip");
    let target = source.with_file_name(format!("{stem}_{level}.mp4"));
    let vf = match fps_cap {
        Some(f) => format!("fps={f},format=yuv420p"),
        None => "format=yuv420p".to_string(),
    };
    let out = Command::new("ffmpeg")
        .args(["-hide_banner", "-loglevel", "error", "-i"])
        .arg(source)
        .args([
            "-vf", &vf, "-c:v", "libx264", "-preset", "slow", "-crf", crf,
            "-x264-params", "aq-mode=3:colorprim=bt709:transfer=bt709:colormatrix=bt709",
            "-pix_fmt", "yuv420p", "-colorspace", "bt709", "-color_primaries", "bt709",
            "-color_trc", "bt709", "-color_range", "tv",
            "-c:a", "aac", "-b:a", audio_rate, "-ar", "48000", "-movflags", "+faststart", "-y",
        ])
        .arg(&target)
        .creation_flags(CREATE_NO_WINDOW)
        .output()
        .map_err(|e| format!("FFmpeg error: {e}"))?;
    if !out.status.success() {
        return Err(String::from_utf8_lossy(&out.stderr).trim().to_string());
    }
    Ok(target)
}

fn seo_slug(title: &str) -> String {
    let mut out = String::new();
    let mut last_dash = false;
    for ch in title.trim().chars() {
        if ch.is_ascii_alphanumeric() {
            out.push(ch.to_ascii_lowercase());
            last_dash = false;
        } else if !last_dash && !out.is_empty() {
            out.push('-');
            last_dash = true;
        }
    }
    out.trim_matches('-').to_string()
}

pub fn youtube_copy(
    source: &Path,
    target_height: u32,
    seo_title: Option<&str>,
    seo_tags: Option<&str>,
) -> Result<PathBuf, String> {
    let stem = source.file_stem().and_then(|s| s.to_str()).unwrap_or("clip");
    let slug = seo_title.map(seo_slug).filter(|s| !s.is_empty());
    let base = slug.as_deref().unwrap_or(stem);
    let target = source.with_file_name(format!("{base}_youtube_{target_height}p.mp4"));
    let vf = format!("scale=-2:{target_height}:flags=lanczos,format=yuv420p");

    let mut cmd = Command::new("ffmpeg");
    cmd.args(["-hide_banner", "-loglevel", "error", "-i"])
        .arg(source)
        .args([
            "-vf", &vf, "-c:v", "libx264", "-preset", "medium", "-crf", "14",
            "-profile:v", "high", "-bf", "2", "-g", "120",
            "-x264-params", "aq-mode=2:deblock=-2,-2:colorprim=bt709:transfer=bt709:colormatrix=bt709",
            "-pix_fmt", "yuv420p", "-colorspace", "bt709", "-color_primaries", "bt709",
            "-color_trc", "bt709", "-color_range", "tv",
            "-c:a", "aac", "-b:a", "320k", "-ar", "48000",
        ]);
    if let Some(t) = seo_title.map(str::trim).filter(|s| !s.is_empty()) {
        cmd.args(["-metadata", &format!("title={t}")]);
    }
    if let Some(tags) = seo_tags.map(str::trim).filter(|s| !s.is_empty()) {
        cmd.args(["-metadata", &format!("comment={tags}")]);
    }
    let out = cmd
        .args(["-movflags", "+faststart", "-y"])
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

#[allow(clippy::too_many_arguments)]
fn start_ffmpeg_ddagrab(
    path: &PathBuf,
    output_idx: usize,
    fps: u32,
    preset_kind: &str,
    color_mode: &str,
    brightness: i32,
    contrast: i32,
    region: Option<(u32, u32, u32, u32)>,
) -> Result<Child, String> {
    let graph = if let Some((x, y, w, h)) = region {
        let ew = (w & !1).max(2);
        let eh = (h & !1).max(2);
        format!(
            "ddagrab=output_idx={output_idx}:framerate={fps}:video_size={ew}x{eh}:offset_x={x}:offset_y={y}:draw_mouse=1:output_fmt=bgra:allow_fallback=0"
        )
    } else {
        format!(
            "ddagrab=output_idx={output_idx}:framerate={fps}:draw_mouse=1:output_fmt=bgra:allow_fallback=0"
        )
    };

    let mut filters = vec!["hwdownload".to_string(), "format=bgra".to_string()];
    if brightness != 0 || contrast != 0 {
        let b = (brightness as f64 / 100.0).clamp(-0.5, 0.5);
        let c = (1.0 + contrast as f64 / 100.0).clamp(0.5, 1.5);
        filters.push(format!("eq=brightness={b:.2}:contrast={c:.2}"));
    }

    let mut cmd = Command::new("ffmpeg");
    cmd.args(["-hide_banner", "-loglevel", "error", "-f", "lavfi", "-i", &graph]);

    if preset_kind == "lossless" {
        filters.push("format=rgb24".to_string());
        cmd.args(["-vf", &filters.join(","), "-c:v", "libx264rgb", "-preset", "veryfast", "-crf", "0", "-pix_fmt", "rgb24"]);
    } else {
        let pix = if color_mode == "444" { "yuv444p" } else { "yuv420p" };
        filters.push(
            "scale=iw:ih:in_range=full:out_color_matrix=bt709:out_range=tv:flags=lanczos+accurate_rnd+full_chroma_int".to_string()
        );
        filters.push(format!("format={pix}"));
        filters.push("setparams=color_primaries=bt709:color_trc=bt709:colorspace=bt709:range=tv".to_string());
        let speed = if fps <= 30 { "fast" } else { "veryfast" };
        cmd.args([
            "-vf", &filters.join(","),
            "-c:v", "libx264", "-preset", speed, "-crf", "14",
            "-x264-params", "no-deblock=1:aq-mode=2:colorprim=bt709:transfer=bt709:colormatrix=bt709",
            "-colorspace", "bt709", "-color_primaries", "bt709",
            "-color_trc", "bt709", "-color_range", "tv",
            "-pix_fmt", pix,
        ]);
    }

    if path.extension().and_then(|e| e.to_str()) == Some("mp4") {
        cmd.args(["-movflags", "+faststart"]);
    }
    cmd.arg("-y")
        .arg(path)
        .creation_flags(CREATE_NO_WINDOW)
        .stdin(Stdio::piped())
        .stdout(Stdio::null())
        .stderr(Stdio::null());

    cmd.spawn().map_err(|e| format!("Failed to start ffmpeg: {e}"))
}

fn compute_bitrate(width: u32, height: u32, fps: u32) -> u32 {
    let pixels_per_sec = u64::from(width) * u64::from(height) * u64::from(fps);
    (pixels_per_sec / 6).clamp(8_000_000, 28_000_000) as u32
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
    audio: Option<AudioSession>,
    pub path: PathBuf,
    video_path: PathBuf,
}

impl Recording {
    #[allow(clippy::too_many_arguments)]
    pub fn start(
        path: PathBuf,
        fps: u32,
        preset: &str,
        color_mode: &str,
        target: &str,
        brightness: i32,
        contrast: i32,
        region: Option<(u32, u32, u32, u32)>,
        system_audio: bool,
        mic_audio: bool,
    ) -> Result<Self, String> {
        let fps = fps.clamp(24, 360);
        let stamp = std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .map(|d| d.as_millis() as u64)
            .unwrap_or(0);
        let folder = path.parent().unwrap_or_else(|| Path::new("."));
        let audio = AudioSession::start(folder, stamp, system_audio, mic_audio);
        let video_path = if audio.is_some() && ffmpeg_available() {
            let ext = path.extension().and_then(|e| e.to_str()).unwrap_or("mkv");
            path.with_file_name(format!("tmp_vid_{stamp}.{ext}"))
        } else {
            path.clone()
        };

        let needs_ffmpeg = preset != "gpu" || color_mode == "444" || region.is_some()
            || brightness != 0 || contrast != 0;

        if needs_ffmpeg && !target.starts_with("window:") && ffmpeg_available() {
            let idx: usize = target.strip_prefix("monitor:").and_then(|s| s.parse().ok()).unwrap_or(0);
            let child = start_ffmpeg_ddagrab(
                &video_path, idx, fps, preset, color_mode, brightness, contrast, region,
            )?;
            return Ok(Self { backend: Backend::Ffmpeg { child }, audio, path, video_path });
        }

        let cursor = CursorCaptureSettings::WithCursor;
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
            let bitrate = compute_bitrate(width, height, fps);
            let options = Options {
                width, height, fps, bitrate, path: video_path.clone(),
                frames: frames.clone(), paused: paused.clone(),
            };
            let settings = Settings::new(
                win, cursor, DrawBorderSettings::Default, SecondaryWindowSettings::Default,
                interval, DirtyRegionSettings::Default, ColorFormat::Bgra8, options,
            );
            let control = Handler::start_free_threaded(settings).map_err(|e| e.to_string())?;
            return Ok(Self { backend: Backend::Wgc { control, frames, paused }, audio, path, video_path });
        }

        let idx: usize = target.strip_prefix("monitor:").and_then(|s| s.parse().ok()).unwrap_or(0);
        let monitors = Monitor::enumerate().map_err(|e| e.to_string())?;
        let monitor = monitors.into_iter().nth(idx)
            .or_else(|| Monitor::primary().ok())
            .ok_or_else(|| "No monitor found.".to_string())?;
        let width = (monitor.width().map_err(|e| e.to_string())? & !1).max(2);
        let height = (monitor.height().map_err(|e| e.to_string())? & !1).max(2);
        let bitrate = compute_bitrate(width, height, fps);
        let options = Options {
            width, height, fps, bitrate, path: video_path.clone(),
            frames: frames.clone(), paused: paused.clone(),
        };
        let settings = Settings::new(
            monitor, cursor, DrawBorderSettings::Default, SecondaryWindowSettings::Default,
            interval, DirtyRegionSettings::Default, ColorFormat::Bgra8, options,
        );
        let control = Handler::start_free_threaded(settings).map_err(|e| e.to_string())?;
        Ok(Self { backend: Backend::Wgc { control, frames, paused }, audio, path, video_path })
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
        std::fs::metadata(&self.video_path).map(|m| m.len()).unwrap_or(0)
    }

    pub fn frame_count(&self) -> u64 {
        match &self.backend {
            Backend::Wgc { frames, .. } => frames.load(Ordering::Relaxed),
            Backend::Ffmpeg { .. } => 0,
        }
    }

    pub fn stop(self) -> Result<u64, String> {
        let wavs = self.audio.map(|a| a.stop()).unwrap_or_default();
        let count = match self.backend {
            Backend::Wgc { control, frames, .. } => {
                let handler = control.callback();
                control.stop().map_err(|e| e.to_string())?;
                let encoder = handler.lock().encoder.take();
                if let Some(encoder) = encoder {
                    encoder.finish().map_err(|e| e.to_string())?;
                }
                frames.load(Ordering::Relaxed)
            }
            Backend::Ffmpeg { mut child } => {
                if let Some(mut stdin) = child.stdin.take() {
                    let _ = stdin.write_all(b"q\n");
                    let _ = stdin.flush();
                    drop(stdin);
                }
                let _ = child.wait();
                0
            }
        };

        if self.video_path != self.path {
            if wavs.is_empty() {
                let _ = std::fs::rename(&self.video_path, &self.path);
            } else {
                let mut cmd = Command::new("ffmpeg");
                cmd.args(["-hide_banner", "-loglevel", "error", "-i"]).arg(&self.video_path);
                for w in &wavs {
                    cmd.arg("-i").arg(w);
                }
                if wavs.len() == 2 {
                    cmd.args([
                        "-filter_complex", "[1:a][2:a]amix=inputs=2:duration=longest:normalize=0[aout]",
                        "-map", "0:v:0", "-map", "[aout]",
                    ]);
                } else {
                    cmd.args(["-map", "0:v:0", "-map", "1:a:0"]);
                }
                let ok = cmd
                    .args(["-c:v", "copy", "-c:a", "aac", "-b:a", "256k", "-ar", "48000", "-shortest", "-y"])
                    .arg(&self.path)
                    .creation_flags(CREATE_NO_WINDOW)
                    .status()
                    .map(|s| s.success())
                    .unwrap_or(false);
                if ok {
                    let _ = std::fs::remove_file(&self.video_path);
                } else {
                    let _ = std::fs::rename(&self.video_path, &self.path);
                }
                for w in &wavs {
                    let _ = std::fs::remove_file(w);
                }
            }
        }
        Ok(count)
    }
}
