#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::path::PathBuf;
use std::sync::Mutex;
use std::time::{SystemTime, UNIX_EPOCH};

use capture::{
    capture_preview_data_url, copy_image_to_clipboard, list_mics as capture_mics,
    list_targets as capture_targets, render_4x_png, take_screenshot as capture_screenshot,
    Recording,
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
fn list_targets() -> Vec<(String, String)> {
    capture_targets()
}

#[tauri::command]
fn list_mics() -> Vec<String> {
    capture_mics()
}

#[tauri::command]
fn set_window_mode(app: tauri::AppHandle, mode: String) {
    if let Some(win) = app.get_webview_window("main") {
        match mode.as_str() {
            "bar" => {
                let _ = win.set_always_on_top(true);
                let _ = win.set_content_protected(true);
                let _ = win.set_size(LogicalSize::new(420.0, 76.0));
            }
            "viewer" => {
                let _ = win.set_always_on_top(false);
                let _ = win.set_content_protected(false);
                let _ = win.set_size(LogicalSize::new(780.0, 620.0));
            }
            "region" => {
                let _ = win.set_always_on_top(false);
                let _ = win.set_content_protected(false);
                let _ = win.set_size(LogicalSize::new(880.0, 600.0));
            }
            _ => {
                let _ = win.set_always_on_top(false);
                let _ = win.set_content_protected(false);
                let _ = win.set_size(LogicalSize::new(500.0, 520.0));
            }
        }
    }
}

#[tauri::command]
fn preview_screen(target: String) -> Result<(u32, u32, String), String> {
    let idx: usize = target.strip_prefix("monitor:").and_then(|s| s.parse().ok()).unwrap_or(0);
    capture_preview_data_url(idx)
}

#[tauri::command]
fn start(
    app: tauri::AppHandle,
    session: State<Session>,
    fps: u32,
    quality: String,
    target: String,
    show_cursor: bool,
    region: Option<(u32, u32, u32, u32)>,
    mic_device: Option<String>,
) -> Result<(String, bool), String> {
    let mut current = session.0.lock().map_err(|e| e.to_string())?;
    if current.is_some() {
        return Err("A recording is already running.".into());
    }
    let folder = recordings_dir(&app)?;
    let stamp = SystemTime::now().duration_since(UNIX_EPOCH).map_err(|e| e.to_string())?.as_secs();
    let path = folder.join(format!("rs_{stamp}.mp4"));
    let recording = Recording::start(
        path, fps, &quality, &target, show_cursor, region, mic_device.as_deref(),
    )?;
    let shown = recording.path.display().to_string();
    let can_pause = recording.supports_pause();
    *current = Some(recording);
    set_window_mode(app, "bar".into());
    Ok((shown, can_pause))
}

#[tauri::command]
fn recording_stats(session: State<Session>) -> u64 {
    session
        .0
        .lock()
        .ok()
        .and_then(|g| g.as_ref().map(|r| r.file_size()))
        .unwrap_or(0)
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
    let folder = recordings_dir(&app)?;
    let stamp = SystemTime::now().duration_since(UNIX_EPOCH).map_err(|e| e.to_string())?.as_secs();
    let path = folder.join(format!("shot_{stamp}.png"));
    let idx: usize = target.strip_prefix("monitor:").and_then(|s| s.parse().ok()).unwrap_or(0);
    let (w, h, copied, data_url) = capture_screenshot(&path, idx, region)?;
    let size = std::fs::metadata(&path).map(|m| m.len()).unwrap_or(0);
    Ok((path.display().to_string(), w, h, size, copied, data_url))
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

use std::path::Path;

fn main() {
    tauri::Builder::default()
        .manage(Session::default())
        .invoke_handler(tauri::generate_handler![
            list_targets,
            list_mics,
            set_window_mode,
            preview_screen,
            start,
            recording_stats,
            set_paused,
            stop,
            take_screenshot,
            copy_screenshot,
            render_4x,
            open_file,
            open_folder,
        ])
        .run(tauri::generate_context!())
        .expect("failed to start the app");
}
