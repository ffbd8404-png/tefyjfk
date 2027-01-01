#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::sync::Mutex;
use std::time::{SystemTime, UNIX_EPOCH};

use capture::{list_targets as capture_targets, Recording};
use tauri::{LogicalSize, Manager, State};

#[derive(Default)]
struct Session(Mutex<Option<Recording>>);

fn recordings_dir(app: &tauri::AppHandle) -> Result<std::path::PathBuf, String> {
    let folder = app.path().video_dir().map_err(|e| e.to_string())?.join("Recordings");
    std::fs::create_dir_all(&folder).map_err(|e| e.to_string())?;
    Ok(folder)
}

#[tauri::command]
fn list_targets() -> Vec<(String, String)> {
    capture_targets()
}

#[tauri::command]
fn start(
    app: tauri::AppHandle,
    session: State<Session>,
    fps: u32,
    quality: String,
    target: String,
    show_cursor: bool,
) -> Result<String, String> {
    let mut current = session.0.lock().map_err(|e| e.to_string())?;
    if current.is_some() {
        return Err("A recording is already running.".into());
    }
    let folder = recordings_dir(&app)?;
    let stamp = SystemTime::now().duration_since(UNIX_EPOCH).map_err(|e| e.to_string())?.as_secs();
    let path = folder.join(format!("rs_{stamp}.mp4"));
    let recording = Recording::start(path, fps, &quality, &target, show_cursor)?;
    let shown = recording.path.display().to_string();
    *current = Some(recording);

    if let Some(win) = app.get_webview_window("main") {
        let _ = win.set_always_on_top(true);
        let _ = win.set_content_protected(true);
        let _ = win.set_size(LogicalSize::new(380.0, 76.0));
    }
    Ok(shown)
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

    if let Some(win) = app.get_webview_window("main") {
        let _ = win.set_always_on_top(false);
        let _ = win.set_content_protected(false);
        let _ = win.set_size(LogicalSize::new(480.0, 440.0));
    }
    Ok((path, frames))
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
            list_targets,
            start,
            set_paused,
            stop,
            open_folder,
        ])
        .run(tauri::generate_context!())
        .expect("failed to start the app");
}
