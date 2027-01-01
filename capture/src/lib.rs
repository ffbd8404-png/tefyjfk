//! Step 1: Windows Graphics Capture into the hardware H.264 encoder.
//! Video only. Frames stay on the GPU.

use std::path::PathBuf;
use std::sync::atomic::{AtomicU64, Ordering};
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

type Error = Box<dyn std::error::Error + Send + Sync>;

#[derive(Clone)]
pub struct Options {
    width: u32,
    height: u32,
    fps: u32,
    path: PathBuf,
    frames: Arc<AtomicU64>,
}

pub struct Handler {
    encoder: Option<VideoEncoder>,
    frames: Arc<AtomicU64>,
}

impl GraphicsCaptureApiHandler for Handler {
    type Flags = Options;
    type Error = Error;

    fn new(ctx: Context<Options>) -> Result<Self, Error> {
        let o = ctx.flags;
        // About 0.1 bit per pixel per frame, suited to screen content.
        let bitrate = (u64::from(o.width) * u64::from(o.height) * u64::from(o.fps) / 10)
            .clamp(2_000_000, 80_000_000) as u32;
        let encoder = VideoEncoder::new(
            VideoSettingsBuilder::new(o.width, o.height).frame_rate(o.fps).bitrate(bitrate),
            AudioSettingsBuilder::default().disabled(true),
            ContainerSettingsBuilder::default(),
            &o.path,
        )?;
        Ok(Self { encoder: Some(encoder), frames: o.frames })
    }

    fn on_frame_arrived(
        &mut self,
        frame: &mut Frame,
        _control: InternalCaptureControl,
    ) -> Result<(), Error> {
        if let Some(encoder) = self.encoder.as_mut() {
            encoder.send_frame(frame)?;
            self.frames.fetch_add(1, Ordering::Relaxed);
        }
        Ok(())
    }
}

/// A running recording of the primary monitor.
pub struct Recording {
    control: CaptureControl<Handler, Error>,
    frames: Arc<AtomicU64>,
    pub path: PathBuf,
}

impl Recording {
    pub fn start(path: PathBuf, fps: u32) -> Result<Self, String> {
        let monitor = Monitor::primary().map_err(|e| e.to_string())?;
        // H.264 needs even dimensions.
        let width = monitor.width().map_err(|e| e.to_string())? & !1;
        let height = monitor.height().map_err(|e| e.to_string())? & !1;
        let fps = fps.clamp(24, 360);
        let frames = Arc::new(AtomicU64::new(0));
        let options = Options { width, height, fps, path: path.clone(), frames: frames.clone() };
        let settings = Settings::new(
            monitor,
            CursorCaptureSettings::Default,
            DrawBorderSettings::Default,
            SecondaryWindowSettings::Default,
            MinimumUpdateIntervalSettings::Custom(Duration::from_secs_f64(1.0 / f64::from(fps))),
            DirtyRegionSettings::Default,
            ColorFormat::Bgra8,
            options,
        );
        let control = Handler::start_free_threaded(settings).map_err(|e| e.to_string())?;
        Ok(Self { control, frames, path })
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
