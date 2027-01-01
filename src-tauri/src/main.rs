#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::path::{Path, PathBuf};
use std::sync::Mutex;
use std::time::{SystemTime, UNIX_EPOCH};

use capture::{
    capture_preview_data_url, compress_video, copy_image_to_clipboard, detect_hw_encoder,
    ffmpeg_available, list_audio_inputs, list_displays_and_windows, list_media_files,
    load_png_info, recommended_fps, render_4x_png, take_screenshot as capture_screenshot,
    trim_video, window_region, youtube_copy, Recording,
};
use tauri::{LogicalSize, Manager, State};

#[derive(Default)]
struct Session(Mutex<Option<Recording>>);

fn recordings_dir(app: &tauri::AppHandle) -> Result<PathBuf, String> {
    let folder = app.path().video_dir().map_err(|e| e.to_string())?.join("Recordings");
    std::fs::create_dir_all(&folder).map_err(|e| e.to_string())?;
    Ok(folder)
}

#[tauri::command]
fn get_env_info() -> (
    Vec<(String, String, u32)>,
    Vec<(String, String)>,
    Vec<String>,
    bool,
    String,
    u32,
) {
    let (displays, windows) = list_displays_and_windows();
    let mics = list_audio_inputs();
    let has_ffmpeg = ffmpeg_available();
    let hw = detect_hw_encoder().to_string();
    let primary_hz = displays.first().map(|d| d.2).unwrap_or(60);
    let auto_fps = recommended_fps(primary_hz, &hw);
    (displays, windows, mics, has_ffmpeg, hw, auto_fps)
}

#[tauri::command]
fn list_files(app: tauri::AppHandle, kind: String) -> Result<Vec<(String, String, u64)>, String> {
    let folder = recordings_dir(&app)?;
    let exts: &[&str] = if kind == "shots" { &["png", "webp"] } else { &["mp4", "mkv"] };
    Ok(list_media_files(&folder, exts))
}

#[tauri::command]
fn set_window_mode(app: tauri::AppHandle, mode: String) {
    if let Some(win) = app.get_webview_window("main") {
        match mode.as_str() {
            "bar" => {
                let _ = win.set_fullscreen(false);
                let _ = win.set_always_on_top(true);
                let _ = win.set_content_protected(true);
                let _ = win.set_size(LogicalSize::new(600.0, 74.0));
            }
            "viewer" => {
                let _ = win.set_fullscreen(false);
                let _ = win.set_always_on_top(false);
                let _ = win.set_content_protected(false);
                let _ = win.set_size(LogicalSize::new(800.0, 640.0));
            }
            "region" => {
                let _ = win.set_always_on_top(true);
                let _ = win.set_content_protected(false);
                let _ = win.set_fullscreen(true);
            }
            _ => {
                let _ = win.set_fullscreen(false);
                let _ = win.set_always_on_top(false);
                let _ = win.set_content_protected(false);
                let _ = win.set_size(LogicalSize::new(780.0, 520.0));
            }
        }
    }
}

#[tauri::command]
fn preview_screen(app: tauri::AppHandle, target: String) -> Result<(u32, u32, String), String> {
    if let Some(win) = app.get_webview_window("main") {
        let _ = win.hide();
    }
    std::thread::sleep(std::time::Duration::from_millis(420));
    let idx: usize = target.strip_prefix("monitor:").and_then(|s| s.parse().ok()).unwrap_or(0);
    let res = capture_preview_data_url(idx);
    if let Some(win) = app.get_webview_window("main") {
        let _ = win.show();
        let _ = win.set_focus();
    }
    res
}

#[tauri::command]
#[allow(clippy::too_many_arguments)]
fn start(
    app: tauri::AppHandle,
    session: State<Session>,
    fps: u32,
    preset: String,
    color_mode: String,
    target: String,
    brightness: i32,
    contrast: i32,
    region: Option<(u32, u32, u32, u32)>,
    system_audio: bool,
    mic_audio: bool,
    mic_device: Option<String>,
) -> Result<(String, bool), String> {
    let mut current = session.0.lock().map_err(|e| e.to_string())?;
    if current.is_some() {
        return Err("A recording is already running.".into());
    }
    let folder = recordings_dir(&app)?;
    let stamp = SystemTime::now().duration_since(UNIX_EPOCH).map_err(|e| e.to_string())?.as_secs();
    let ext = if preset == "lossless" || color_mode == "444" {
        "mkv"
    } else {
        "mp4"
    };
    let path = folder.join(format!("rs_{stamp}.{ext}"));
    let recording = Recording::start(
        path,
        fps,
        &preset,
        &color_mode,
        &target,
        brightness,
        contrast,
        region,
        system_audio,
        mic_audio,
        mic_device.as_deref(),
    )?;
    let shown = recording.path.display().to_string();
    let can_pause = recording.supports_pause();
    *current = Some(recording);
    set_window_mode(app, "bar".into());
    Ok((shown, can_pause))
}

#[tauri::command]
fn recording_stats(session: State<Session>) -> (u64, u64) {
    session
        .0
        .lock()
        .ok()
        .and_then(|g| g.as_ref().map(|r| (r.file_size(), r.frame_count())))
        .unwrap_or((0, 0))
}

#[tauri::command]
fn hide_bar(app: tauri::AppHandle) {
    if let Some(win) = app.get_webview_window("main") {
        let _ = win.minimize();
    }
}

#[link(name = "kernel32")]
extern "system" {
    fn GetSystemTimes(idle: *mut [u32; 2], kernel: *mut [u32; 2], user: *mut [u32; 2]) -> i32;
}

fn ft_to_u64(ft: [u32; 2]) -> u64 {
    ((ft[1] as u64) << 32) | (ft[0] as u64)
}

static PREV_CPU: Mutex<(u64, u64)> = Mutex::new((0, 0));

#[tauri::command]
fn get_telemetry() -> (Option<u32>, Option<i32>) {
    let mut idle = [0u32; 2];
    let mut kernel = [0u32; 2];
    let mut user = [0u32; 2];
    let ok = unsafe { GetSystemTimes(&mut idle, &mut kernel, &mut user) };
    if ok == 0 {
        return (None, None);
    }
    let idle_t = ft_to_u64(idle);
    let total_t = ft_to_u64(kernel) + ft_to_u64(user);
    let mut prev = PREV_CPU.lock().unwrap_or_else(|e| e.into_inner());
    let (p_idle, p_total) = *prev;
    *prev = (idle_t, total_t);
    if p_total == 0 || total_t <= p_total {
        return (None, None);
    }
    let d_total = total_t - p_total;
    let d_idle = idle_t.saturating_sub(p_idle);
    let pct = (((d_total.saturating_sub(d_idle)) as f64 / d_total as f64) * 100.0).round() as u32;
    (Some(pct.min(100)), None)
}

#[tauri::command]
fn set_paused(session: State<Session>, paused: bool) -> Result<bool, String> {
    let current = session.0.lock().map_err(|e| e.to_string())?;
    let rec = current.as_ref().ok_or("Not recording.")?;
    rec.set_paused(paused);
    Ok(paused)
}

#[tauri::command]
fn stop(app: tauri::AppHandle, session: State<Session>) -> Result<(String, u64), String> {
    let recording = session.0.lock().map_err(|e| e.to_string())?.take().ok_or("Not recording.")?;
    let path = recording.path.display().to_string();
    let frames = recording.stop()?;
    set_window_mode(app, "main".into());
    Ok((path, frames))
}

#[tauri::command]
fn take_screenshot(
    app: tauri::AppHandle,
    target: String,
    region: Option<(u32, u32, u32, u32)>,
) -> Result<(String, u32, u32, u64, bool, String), String> {
    if let Some(win) = app.get_webview_window("main") {
        let _ = win.hide();
    }
    std::thread::sleep(std::time::Duration::from_millis(420));
    let folder = recordings_dir(&app)?;
    let stamp = SystemTime::now().duration_since(UNIX_EPOCH).map_err(|e| e.to_string())?.as_secs();
    let path = folder.join(format!("shot_{stamp}.png"));
    let idx: usize = target.strip_prefix("monitor:").and_then(|s| s.parse().ok()).unwrap_or(0);
    let effective_region = if let Some(title) = target.strip_prefix("window:") {
        Some(window_region(title)?)
    } else {
        region
    };
    let res = capture_screenshot(&path, idx, effective_region);
    if let Some(win) = app.get_webview_window("main") {
        let _ = win.show();
        let _ = win.set_focus();
    }
    let (w, h, copied, data_url) = res?;
    let size = std::fs::metadata(&path).map(|m| m.len()).unwrap_or(0);
    Ok((path.display().to_string(), w, h, size, copied, data_url))
}

#[tauri::command]
fn load_screenshot(path: String) -> Result<(u32, u32, u64, String), String> {
    load_png_info(Path::new(&path))
}

#[tauri::command]
fn copy_screenshot(path: String) -> bool {
    copy_image_to_clipboard(Path::new(&path))
}

#[tauri::command]
fn render_4x(path: String) -> Result<String, String> {
    let out = render_4x_png(Path::new(&path))?;
    Ok(out.display().to_string())
}

#[tauri::command]
fn run_trim(path: String, start_sec: f64, end_sec: f64) -> Result<String, String> {
    let out = trim_video(Path::new(&path), start_sec, end_sec)?;
    Ok(out.display().to_string())
}

#[tauri::command]
fn run_compress(path: String, level: String) -> Result<String, String> {
    let out = compress_video(Path::new(&path), &level)?;
    Ok(out.display().to_string())
}

#[tauri::command]
fn run_youtube(
    path: String,
    height: u32,
    seo_title: Option<String>,
    seo_tags: Option<String>,
) -> Result<String, String> {
    let out = youtube_copy(Path::new(&path), height, seo_title.as_deref(), seo_tags.as_deref())?;
    Ok(out.display().to_string())
}

#[tauri::command]
fn open_file(path: String) -> Result<(), String> {
    std::process::Command::new("explorer")
        .arg(path)
        .spawn()
        .map_err(|e| e.to_string())?;
    Ok(())
}

#[tauri::command]
fn open_folder(app: tauri::AppHandle) -> Result<(), String> {
    let folder = recordings_dir(&app)?;
    std::process::Command::new("explorer")
        .arg(folder)
        .spawn()
        .map_err(|e| e.to_string())?;
    Ok(())
}

fn main() {
    tauri::Builder::default()
        .manage(Session::default())
        .invoke_handler(tauri::generate_handler![
            get_env_info,
            list_files,
            set_window_mode,
            preview_screen,
            start,
            recording_stats,
            hide_bar,
            get_telemetry,
            set_paused,
            stop,
            take_screenshot,
            load_screenshot,
            copy_screenshot,
            render_4x,
            run_trim,
            run_compress,
            run_youtube,
            open_file,
            open_folder,
        ])
        .run(tauri::generate_context!())
        .expect("failed to start the app");
}
