use std::sync::Mutex;
use tauri::{Manager, RunEvent};
use tauri_plugin_shell::{process::CommandChild, ShellExt};

/// Holds the active Python FastAPI sidecar process so it is cleanly terminated on app exit.
struct SidecarState(Mutex<Option<CommandChild>>);

#[tauri::command]
fn get_engine_url() -> String {
    "http://127.0.0.1:8765".to_string()
}

#[cfg_attr(mobile, tauri::mobile_entry_point)]
pub fn run() {
    let app = tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_shell::init())
        .manage(SidecarState(Mutex::new(None)))
        .invoke_handler(tauri::generate_handler![get_engine_url])
        .setup(|app| {
            // Auto-spawn bundled `framecull-engine` Python sidecar in release/packaged builds.
            // In dev mode, if the binary isn't bundled yet, log a warning so `uvicorn main:app` can run separately.
            if let Ok(sidecar_cmd) = app.shell().sidecar("framecull-engine") {
                match sidecar_cmd.spawn() {
                    Ok((_rx, child)) => {
                        if let Some(state) = app.try_state::<SidecarState>() {
                            if let Ok(mut guard) = state.0.lock() {
                                *guard = Some(child);
                            }
                        }
                    }
                    Err(err) => {
                        eprintln!("[FrameCull] Sidecar tidak dapat dijalankan otomatis: {err}");
                    }
                }
            }
            Ok(())
        })
        .build(tauri::generate_context!())
        .expect("error while building FrameCull Tauri application");

    app.run(|app_handle, event| {
        if let RunEvent::ExitRequested { .. } | RunEvent::Exit = event {
            if let Some(state) = app_handle.try_state::<SidecarState>() {
                if let Ok(mut guard) = state.0.lock() {
                    if let Some(child) = guard.take() {
                        let _ = child.kill();
                    }
                }
            }
        }
    });
}
