#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

use std::sync::Mutex;
use std::time::{SystemTime, UNIX_EPOCH};

use capture::Recording;
use tauri::{Manager, State};

#[derive(Default)]
struct Session(Mutex<Option<Recording>>);

#[tauri::command]
fn start(app: tauri::AppHandle, session: State<Session>, fps: u32) -> Result<String, String> {
    let mut current = session.0.lock().map_err(|e| e.to_string())?;
    if current.is_some() {
        return Err("A recording is already running.".into());
    }
    let folder = app.path().video_dir().map_err(|e| e.to_string())?.join("Recordings");
    std::fs::create_dir_all(&folder).map_err(|e| e.to_string())?;
    let stamp = SystemTime::now().duration_since(UNIX_EPOCH).map_err(|e| e.to_string())?.as_secs();
    let path = folder.join(format!("rs_{stamp}.mp4"));
    let recording = Recording::start(path, fps)?;
    let shown = recording.path.display().to_string();
    *current = Some(recording);
    Ok(shown)
}

#[tauri::command]
fn stop(session: State<Session>) -> Result<(String, u64), String> {
    let recording = session.0.lock().map_err(|e| e.to_string())?.take().ok_or("Not recording.")?;
    let path = recording.path.display().to_string();
    let frames = recording.stop()?;
    Ok((path, frames))
}

fn main() {
    tauri::Builder::default()
        .manage(Session::default())
        .invoke_handler(tauri::generate_handler![start, stop])
        .run(tauri::generate_context!())
        .expect("failed to start the app");
}
