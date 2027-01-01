//! Windows Graphics Capture into the hardware H.264 encoder.
//! Supports monitors, windows, quality bitrates, cursor toggle, and pause/resume.

use std::path::PathBuf;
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

fn compute_bitrate(width: u32, height: u32, fps: u32, quality: &str) -> u32 {
    let pixels_per_sec = u64::from(width) * u64::from(height) * u64::from(fps);
    let (divisor, min_bps, max_bps) = match quality {
        "ultra" => (2, 25_000_000_u64, 80_000_000_u64),
        "high" => (3, 15_000_000_u64, 65_000_000_u64),
        _ => (8, 6_000_000_u64, 40_000_000_u64),
    };
    (pixels_per_sec / divisor).clamp(min_bps, max_bps) as u32
}

/// A running recording of a monitor or window.
pub struct Recording {
    control: CaptureControl<Handler, Error>,
    frames: Arc<AtomicU64>,
    paused: Arc<AtomicBool>,
    pub path: PathBuf,
}

impl Recording {
    pub fn start(
        path: PathBuf,
        fps: u32,
        quality: &str,
        target: &str,
        show_cursor: bool,
    ) -> Result<Self, String> {
        let fps = fps.clamp(24, 360);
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
            return Ok(Self { control, frames, paused, path });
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
        Ok(Self { control, frames, paused, path })
    }

    pub fn set_paused(&self, paused: bool) {
        self.paused.store(paused, Ordering::Relaxed);
    }

    /// Stops capture, finishes the MP4 and returns the number of frames written.
    pub fn stop(self) -> Result<u64, String> {
        let handler = self.control.callback();
        self.control.stop().map_err(|e| e.to_string())?;
        let encoder = handler.lock().encoder.take();
        if let Some(encoder) = encoder {
            encoder.finish().map_err(|e| e.to_string())?;
        }
        Ok(self.frames.load(Ordering::Relaxed))
    }
}
