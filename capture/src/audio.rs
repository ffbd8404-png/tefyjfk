//! WASAPI System Sound (loopback) and Microphone capture into WAV files.

use std::collections::VecDeque;
use std::fs::File;
use std::io::{Seek, SeekFrom, Write};
use std::path::PathBuf;
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::Arc;
use std::thread::{self, JoinHandle};
use std::time::Duration;

use wasapi::{
    get_default_device, initialize_mta, Direction, SampleType, ShareMode, WaveFormat,
};

fn write_wav_header(
    file: &mut File,
    format_tag: u16,
    channels: u16,
    sample_rate: u32,
    bits: u16,
) -> std::io::Result<()> {
    let block_align = channels * (bits / 8);
    let byte_rate = sample_rate * u32::from(block_align);
    file.write_all(b"RIFF")?;
    file.write_all(&0u32.to_le_bytes())?;
    file.write_all(b"WAVEfmt ")?;
    file.write_all(&16u32.to_le_bytes())?;
    file.write_all(&format_tag.to_le_bytes())?;
    file.write_all(&channels.to_le_bytes())?;
    file.write_all(&sample_rate.to_le_bytes())?;
    file.write_all(&byte_rate.to_le_bytes())?;
    file.write_all(&block_align.to_le_bytes())?;
    file.write_all(&bits.to_le_bytes())?;
    file.write_all(b"data")?;
    file.write_all(&0u32.to_le_bytes())?;
    Ok(())
}

fn finalize_wav_header(file: &mut File, data_bytes: u32) {
    if file.seek(SeekFrom::Start(4)).is_ok() {
        let _ = file.write_all(&(36u32.saturating_add(data_bytes)).to_le_bytes());
    }
    if file.seek(SeekFrom::Start(40)).is_ok() {
        let _ = file.write_all(&data_bytes.to_le_bytes());
    }
    let _ = file.flush();
}

/// Keeps the Windows audio engine rendering silent packets so WASAPI loopback
/// never stalls when no application is playing sound.
fn start_silent_render(stop: Arc<AtomicBool>) -> JoinHandle<()> {
    thread::spawn(move || {
        let _ = initialize_mta();
        let Ok(dev) = get_default_device(&Direction::Render) else { return };
        let Ok(mut client) = dev.get_iaudioclient() else { return };
        let Ok(fmt) = client.get_mixformat() else { return };
        if client.initialize_client(&fmt, 200_000, &Direction::Render, &ShareMode::Shared, false).is_err() {
            return;
        }
        let Ok(render) = client.get_audiorenderclient() else { return };
        let Ok(buf_frames) = client.get_bufferframecount() else { return };
        let buf_frames = buf_frames as usize;
        let align = usize::from(fmt.get_nchannels()) * usize::from(fmt.get_bitspersample() / 8);
        let silence = vec![0u8; buf_frames * align];
        let _ = render.write_to_device(buf_frames, &silence, None);
        if client.start_stream().is_err() {
            return;
        }
        while !stop.load(Ordering::Relaxed) {
            if let Ok(pad) = client.get_current_padding() {
                let avail = buf_frames.saturating_sub(pad as usize);
                if avail > 0 {
                    let bytes = avail * align;
                    if bytes <= silence.len() {
                        let _ = render.write_to_device(avail, &silence[..bytes], None);
                    }
                }
            }
            thread::sleep(Duration::from_millis(10));
        }
        let _ = client.stop_stream();
    })
}

fn spawn_capture_thread(
    device_dir: Direction,
    path: PathBuf,
    stop: Arc<AtomicBool>,
) -> JoinHandle<Option<PathBuf>> {
    thread::spawn(move || {
        let _ = initialize_mta();
        let is_loopback = matches!(device_dir, Direction::Render);
        let silence_handle = if is_loopback {
            Some(start_silent_render(stop.clone()))
        } else {
            None
        };

        let device = get_default_device(&device_dir).ok()?;
        let mut client = device.get_iaudioclient().ok()?;
        let fmt: WaveFormat = client.get_mixformat().ok()?;
        let channels = fmt.get_nchannels();
        let rate = fmt.get_samplespersec();
        let bits = fmt.get_bitspersample();
        let tag = match fmt.get_subformat() {
            Ok(SampleType::Float) => 3u16,
            _ => 1u16,
        };

        client.initialize_client(&fmt, 200_000, &Direction::Capture, &ShareMode::Shared, false).ok()?;
        let capture = client.get_audiocaptureclient().ok()?;
        let mut file = File::create(&path).ok()?;
        write_wav_header(&mut file, tag, channels, rate, bits).ok()?;
        client.start_stream().ok()?;

        let mut deque: VecDeque<u8> = VecDeque::with_capacity(48000 * 8);
        let mut total_bytes: u32 = 0;

        while !stop.load(Ordering::Relaxed) {
            if capture.read_from_device_to_deque(&mut deque).is_ok() && !deque.is_empty() {
                let (a, b) = deque.as_slices();
                if file.write_all(a).is_ok() {
                    total_bytes = total_bytes.saturating_add(a.len() as u32);
                }
                if !b.is_empty() && file.write_all(b).is_ok() {
                    total_bytes = total_bytes.saturating_add(b.len() as u32);
                }
                deque.clear();
            }
            thread::sleep(Duration::from_millis(10));
        }

        let _ = client.stop_stream();
        if let Some(sh) = silence_handle {
            let _ = sh.join();
        }
        finalize_wav_header(&mut file, total_bytes);
        if total_bytes > 0 {
            Some(path)
        } else {
            let _ = std::fs::remove_file(&path);
            None
        }
    })
}

pub struct AudioSession {
    stop: Arc<AtomicBool>,
    handles: Vec<JoinHandle<Option<PathBuf>>>,
}

impl AudioSession {
    pub fn start(folder: &std::path::Path, stamp: u64, system: bool, mic: bool) -> Option<Self> {
        if !system && !mic {
            return None;
        }
        let stop = Arc::new(AtomicBool::new(false));
        let mut handles = Vec::new();
        if system {
            let p = folder.join(format!("sys_{stamp}.wav"));
            handles.push(spawn_capture_thread(Direction::Render, p, stop.clone()));
        }
        if mic {
            let p = folder.join(format!("mic_{stamp}.wav"));
            handles.push(spawn_capture_thread(Direction::Capture, p, stop.clone()));
        }
        Some(Self { stop, handles })
    }

    pub fn stop(self) -> Vec<PathBuf> {
        self.stop.store(true, Ordering::Relaxed);
        let mut files = Vec::new();
        for h in self.handles {
            if let Ok(Some(path)) = h.join() {
                files.push(path);
            }
        }
        files
    }
}
