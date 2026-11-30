#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

mod backend;
mod connection;

use connection::ConnectionSettings;
use std::sync::Mutex;
use tauri::{Manager, WebviewUrl, WebviewWindow};
use tauri_plugin_dialog::DialogExt;

#[derive(Default)]
struct DesktopState {
    backend: Mutex<Option<backend::ManagedBackend>>,
    operation: tokio::sync::Mutex<()>,
}

fn is_packaged_launcher(label: &str, url: &url::Url) -> bool {
    let packaged = (url.scheme() == "tauri" && url.host_str() == Some("localhost"))
        || (matches!(url.scheme(), "http" | "https") && url.host_str() == Some("tauri.localhost"));
    label == "launcher" && packaged
}

fn launcher_only(window: &WebviewWindow) -> Result<(), String> {
    let url = window.url().map_err(|_| "E_DESKTOP_ORIGIN")?;
    if !is_packaged_launcher(window.label(), &url) {
        return Err("E_DESKTOP_ORIGIN: 工作台不能调用原生管理命令".into());
    }
    Ok(())
}

#[tauri::command]
fn load_connection_settings(
    app: tauri::AppHandle,
    window: WebviewWindow,
) -> Result<ConnectionSettings, String> {
    launcher_only(&window)?;
    let directory = app
        .path()
        .app_data_dir()
        .map_err(|_| "E_DESKTOP_SETTINGS")?;
    connection::load(&directory.join("connection.json"))
}

#[tauri::command]
async fn choose_config_file(
    app: tauri::AppHandle,
    window: WebviewWindow,
) -> Result<Option<String>, String> {
    launcher_only(&window)?;
    tauri::async_runtime::spawn_blocking(move || {
        app.dialog()
            .file()
            .set_title("选择 QueryPilot 后端配置文件（.env）")
            .blocking_pick_file()
            .map(|file| {
                file.into_path()
                    .map(|path| path.to_string_lossy().to_string())
                    .map_err(|_| "E_DESKTOP_CONFIG".into())
            })
            .transpose()
    })
    .await
    .map_err(|_| "E_DESKTOP_DIALOG".to_string())?
}

fn close_workspace(app: &tauri::AppHandle) {
    if let Some(window) = app.get_webview_window("workspace") {
        let _ = window.destroy();
    }
}

fn show_workspace(
    app: &tauri::AppHandle,
    target: url::Url,
    profile: std::path::PathBuf,
) -> Result<(), String> {
    close_workspace(app);
    std::fs::create_dir_all(&profile).map_err(|_| "E_DESKTOP_PROFILE: 无法创建独立会话目录")?;
    let allowed = target.origin();
    let window = tauri::WebviewWindowBuilder::new(app, "workspace", WebviewUrl::External(target))
        .data_directory(profile)
        .title("QueryPilot")
        .inner_size(1360.0, 900.0)
        .min_inner_size(960.0, 650.0)
        .on_navigation(move |url| {
            matches!(url.scheme(), "http" | "https") && url.origin() == allowed
        })
        .build()
        .map_err(|_| "E_DESKTOP_WINDOW: 无法打开工作台")?;
    let handle = app.clone();
    window.on_window_event(move |event| {
        if matches!(event, tauri::WindowEvent::Destroyed) {
            if let Some(launcher) = handle.get_webview_window("launcher") {
                let _ = launcher.show();
                let _ = launcher.set_focus();
            }
        }
    });
    if let Some(launcher) = app.get_webview_window("launcher") {
        let _ = launcher.hide();
    }
    Ok(())
}

#[tauri::command]
async fn connect_workspace(
    app: tauri::AppHandle,
    window: WebviewWindow,
    state: tauri::State<'_, DesktopState>,
    settings: ConnectionSettings,
) -> Result<(), String> {
    launcher_only(&window)?;
    let _guard = state
        .operation
        .try_lock()
        .map_err(|_| "E_DESKTOP_BUSY: 连接操作正在进行")?;
    let settings = connection::validate(settings)?;
    let directory = app
        .path()
        .app_data_dir()
        .map_err(|_| "E_DESKTOP_SETTINGS")?;
    std::fs::create_dir_all(&directory).map_err(|_| "E_DESKTOP_SETTINGS")?;
    let mut new_backend = None;
    let base = if settings.mode == "local" {
        let resources = app
            .path()
            .resource_dir()
            .map_err(|_| "E_DESKTOP_RESOURCES")?;
        let config = std::path::PathBuf::from(&settings.env_file);
        let data = directory.clone();
        let owned = tauri::async_runtime::spawn_blocking(move || {
            backend::start(&resources, &data, &config)
        })
        .await
        .map_err(|_| "E_DESKTOP_BACKEND_START".to_string())??;
        let url = connection::service_url(&owned.url)?;
        new_backend = Some(owned);
        url
    } else {
        connection::service_url(&settings.server_url)?
    };
    let target = connection::verify_service(&base).await?;
    let profile = directory
        .join("profiles")
        .join(connection::profile_key(&settings, &base));
    connection::save(&directory.join("connection.json"), settings)?;
    show_workspace(&app, target, profile)?;
    let previous = std::mem::replace(
        &mut *state.backend.lock().map_err(|_| "E_DESKTOP_STATE")?,
        new_backend,
    );
    // Keep potentially blocking shutdown off the native UI thread.
    tauri::async_runtime::spawn_blocking(move || drop(previous));
    Ok(())
}

#[tauri::command]
async fn stop_local_backend(
    app: tauri::AppHandle,
    window: WebviewWindow,
    state: tauri::State<'_, DesktopState>,
) -> Result<(), String> {
    launcher_only(&window)?;
    let _guard = state.operation.try_lock().map_err(|_| "E_DESKTOP_BUSY")?;
    let owned = state.backend.lock().map_err(|_| "E_DESKTOP_STATE")?.take();
    if owned.is_some() {
        close_workspace(&app);
    }
    tauri::async_runtime::spawn_blocking(move || drop(owned))
        .await
        .map_err(|_| "E_DESKTOP_STOP".to_string())?;
    Ok(())
}

fn main() {
    let app = tauri::Builder::default()
        .plugin(tauri_plugin_single_instance::init(|app, _, _| {
            if let Some(window) = app
                .get_webview_window("workspace")
                .or_else(|| app.get_webview_window("launcher"))
            {
                let _ = window.show();
                let _ = window.set_focus();
            }
        }))
        .plugin(tauri_plugin_dialog::init())
        .manage(DesktopState::default())
        .invoke_handler(tauri::generate_handler![
            load_connection_settings,
            choose_config_file,
            connect_workspace,
            stop_local_backend
        ])
        .build(tauri::generate_context!())
        .expect("QueryPilot desktop initialization failed");
    app.run(|handle, event| {
        if matches!(event, tauri::RunEvent::Exit) {
            if let Ok(mut backend) = handle.state::<DesktopState>().backend.lock() {
                drop(backend.take());
            }
        }
    });
}

#[cfg(test)]
mod tests {
    use super::*;
    #[test]
    fn native_management_is_limited_to_the_packaged_launcher() {
        for origin in ["tauri://localhost/", "http://tauri.localhost/index.html"] {
            let url = url::Url::parse(origin).unwrap();
            assert!(is_packaged_launcher("launcher", &url));
            assert!(!is_packaged_launcher("workspace", &url));
        }
        for origin in [
            "https://query.example.com",
            "http://127.0.0.1:8000",
            "https://tauri.localhost.example.com",
        ] {
            assert!(!is_packaged_launcher(
                "launcher",
                &url::Url::parse(origin).unwrap()
            ));
        }
    }
}
