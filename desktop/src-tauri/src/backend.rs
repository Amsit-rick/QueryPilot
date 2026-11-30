use serde::Deserialize;
use std::{
    fs,
    path::{Path, PathBuf},
    process::{Child, Command, Stdio},
    thread,
    time::{Duration, Instant},
};

#[derive(Deserialize)]
struct Ready {
    desktop_protocol: u32,
    url: String,
    pid: u32,
    parent_pid: u32,
}

pub struct ManagedBackend {
    child: Child,
    ready_file: PathBuf,
    pub url: String,
}

impl Drop for ManagedBackend {
    fn drop(&mut self) {
        // Closing our pipe requests graceful shutdown, including if the UI
        // crashes. Never stop by port, image name, or an unrelated process ID.
        drop(self.child.stdin.take());
        for _ in 0..50 {
            match self.child.try_wait() {
                Ok(Some(_)) => {
                    let _ = fs::remove_file(&self.ready_file);
                    return;
                }
                Err(_) => break,
                Ok(None) => thread::sleep(Duration::from_millis(100)),
            }
        }
        let _ = self.child.kill();
        let _ = self.child.wait();
        let _ = fs::remove_file(&self.ready_file);
    }
}

pub fn start(
    resource_dir: &Path,
    state_dir: &Path,
    env_file: &Path,
) -> Result<ManagedBackend, String> {
    start_executable(
        &resource_dir.join("backend/querypilot-backend.exe"),
        state_dir,
        env_file,
    )
}

fn start_executable(
    executable: &Path,
    state_dir: &Path,
    env_file: &Path,
) -> Result<ManagedBackend, String> {
    if !env_file.is_file() {
        return Err("E_DESKTOP_CONFIG: 所选配置文件不存在".into());
    }
    if !executable.is_file() {
        return Err(
            "E_DESKTOP_BACKEND_MISSING: 当前安装未包含本机后端，请使用一体化构建或连接已有服务"
                .into(),
        );
    }
    let logs = state_dir.join("logs");
    fs::create_dir_all(&logs).map_err(|_| "E_DESKTOP_LOG: 无法创建日志目录")?;
    let id = uuid::Uuid::new_v4().to_string();
    let ready_file = state_dir.join(format!("ready-{id}.json"));
    let stdout =
        fs::File::create(logs.join(format!("backend-{id}.log"))).map_err(|_| "E_DESKTOP_LOG")?;
    let stderr = stdout.try_clone().map_err(|_| "E_DESKTOP_LOG")?;
    let mut command = Command::new(executable);
    command
        .args(["--env-file"])
        .arg(env_file)
        .args(["--ready-file"])
        .arg(&ready_file)
        .arg("--watch-parent-stdin")
        .stdin(Stdio::piped())
        .stdout(stdout)
        .stderr(stderr);
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        command.creation_flags(0x08000000); // CREATE_NO_WINDOW
    }
    let child = command
        .spawn()
        .map_err(|_| "E_DESKTOP_BACKEND_START: 无法启动随包后端")?;
    let owned = ManagedBackend {
        child,
        ready_file,
        url: String::new(),
    };
    wait_for_ready(owned, Duration::from_secs(45))
}

// Private deadline injection keeps fault tests short without exposing process
// paths, commands or startup budgets to a WebView or to saved user settings.
fn wait_for_ready(
    mut owned: ManagedBackend,
    startup_timeout: Duration,
) -> Result<ManagedBackend, String> {
    let deadline = Instant::now() + startup_timeout;
    while Instant::now() < deadline {
        if owned
            .child
            .try_wait()
            .map_err(|_| "E_DESKTOP_BACKEND_START")?
            .is_some()
        {
            return Err("E_DESKTOP_BACKEND_START: 后端提前退出，请核对配置和专用日志".into());
        }
        if let Ok(bytes) = fs::read(&owned.ready_file) {
            if bytes.len() <= 4096 {
                if let Ok(ready) = serde_json::from_slice::<Ready>(&bytes) {
                    if ready.desktop_protocol == 1
                        && (ready.pid == owned.child.id() || ready.parent_pid == owned.child.id())
                    {
                        let url = crate::connection::service_url(&ready.url)?;
                        if url.scheme() != "http" || url.host_str() != Some("127.0.0.1") {
                            return Err("E_DESKTOP_BACKEND_READY: 就绪地址不是本机回环地址".into());
                        }
                        owned.url = ready.url;
                        return Ok(owned);
                    }
                }
            }
        }
        thread::sleep(Duration::from_millis(100));
    }
    Err("E_DESKTOP_BACKEND_TIMEOUT: 后端未在 45 秒内就绪，请核对依赖服务与日志".into())
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::io::Read;

    // Invoke this same test binary as a real child process. It can only be
    // selected by the private Rust test harness, never by a desktop command.
    #[test]
    #[ignore = "private subprocess fixture, exercised by the fault tests"]
    fn fault_child_fixture() {
        let Ok(mode) = std::env::var("QP_TEST_CHILD_MODE") else {
            return;
        };
        let ready = PathBuf::from(std::env::var_os("QP_TEST_READY").unwrap());
        let stopped = ready.with_extension("stopped");
        if mode == "exit" {
            fs::write(&stopped, b"early exit").unwrap();
            return;
        }
        let pid = std::process::id();
        let payload = match mode.as_str() {
            "malformed" => b"{partial".to_vec(),
            "oversized" => vec![b'x'; 4097],
            "wrong-pid" => serde_json::to_vec(&serde_json::json!({
                "desktop_protocol": 1, "url": "http://127.0.0.1:43210",
                "pid": 0, "parent_pid": 0
            })).unwrap(),
            "remote" | "ready" => serde_json::to_vec(&serde_json::json!({
                "desktop_protocol": 1,
                "url": if mode == "remote" {"https://example.invalid"} else {"http://127.0.0.1:43210"},
                "pid": pid, "parent_pid": 0
            })).unwrap(),
            _ => Vec::new(),
        };
        if !payload.is_empty() {
            fs::write(&ready, payload).unwrap();
        }
        let mut bytes = Vec::new();
        std::io::stdin().read_to_end(&mut bytes).unwrap();
        fs::write(stopped, b"owned pipe closed").unwrap();
    }

    fn fault_child(root: &Path, mode: &str) -> ManagedBackend {
        let ready_file = root.join(format!("ready-{}.json", uuid::Uuid::new_v4()));
        let mut command = Command::new(std::env::current_exe().unwrap());
        command
            .args([
                "--exact",
                "backend::tests::fault_child_fixture",
                "--ignored",
                "--nocapture",
            ])
            .env("QP_TEST_CHILD_MODE", mode)
            .env("QP_TEST_READY", &ready_file)
            .stdin(Stdio::piped())
            .stdout(Stdio::null())
            .stderr(Stdio::null());
        #[cfg(windows)]
        {
            use std::os::windows::process::CommandExt;
            command.creation_flags(0x08000000);
        }
        ManagedBackend {
            child: command.spawn().unwrap(),
            ready_file,
            url: String::new(),
        }
    }

    fn exercise_fault(mode: &str, expected_code: &str) {
        let root = std::env::temp_dir().join(format!("querypilot-fault-{}", uuid::Uuid::new_v4()));
        fs::create_dir(&root).unwrap();
        let mut unrelated = fault_child(&root, "hang");
        let child = fault_child(&root, mode);
        let ready = child.ready_file.clone();
        let result = wait_for_ready(child, Duration::from_secs(1));
        assert!(matches!(result, Err(message) if message.starts_with(expected_code)));
        assert!(!ready.exists(), "failed handshake file must be removed");
        assert!(
            ready.with_extension("stopped").is_file(),
            "failed owned child must exit"
        );
        assert!(
            unrelated.child.try_wait().unwrap().is_none(),
            "another process must survive"
        );

        // A failed launch must not poison a later attempt in the same state dir.
        let recovered =
            wait_for_ready(fault_child(&root, "ready"), Duration::from_secs(5)).unwrap();
        let ready = recovered.ready_file.clone();
        assert_eq!(recovered.url, "http://127.0.0.1:43210");
        drop(recovered);
        assert!(!ready.exists());
        assert!(ready.with_extension("stopped").is_file());
        drop(unrelated);
        fs::remove_dir_all(root).unwrap();
    }

    #[test]
    fn startup_timeout_cleans_owned_child_and_allows_retry() {
        exercise_fault("hang", "E_DESKTOP_BACKEND_TIMEOUT");
    }

    #[test]
    fn early_exit_cleans_handshake_and_allows_retry() {
        exercise_fault("exit", "E_DESKTOP_BACKEND_START");
    }

    #[test]
    fn malformed_or_oversized_ready_cannot_complete_startup() {
        for mode in ["malformed", "oversized"] {
            exercise_fault(mode, "E_DESKTOP_BACKEND_TIMEOUT");
        }
    }

    #[test]
    fn forged_process_identity_cannot_complete_startup() {
        exercise_fault("wrong-pid", "E_DESKTOP_BACKEND_TIMEOUT");
    }

    #[test]
    fn remote_ready_url_is_rejected_and_child_stops() {
        exercise_fault("remote", "E_DESKTOP_BACKEND_READY");
    }

    #[test]
    fn missing_configuration_is_rejected_before_a_process_is_spawned() {
        let root =
            std::env::temp_dir().join(format!("querypilot-missing-{}", uuid::Uuid::new_v4()));
        let result = start(&root, &root, &root.join("missing.env"));
        assert!(matches!(result, Err(message) if message.starts_with("E_DESKTOP_CONFIG")));
        assert!(!root.exists());
    }

    #[test]
    #[ignore = "requires the separately built Windows backend directory bundle"]
    fn packaged_child_is_ready_and_stops_when_its_owned_pipe_closes() {
        let project = Path::new(env!("CARGO_MANIFEST_DIR"))
            .parent()
            .unwrap()
            .parent()
            .unwrap();
        let executable =
            project.join("desktop/resources/backend/querypilot-backend/querypilot-backend.exe");
        assert!(
            executable.is_file(),
            "build the backend before running ignored tests"
        );
        let root =
            std::env::temp_dir().join(format!("querypilot-native-child-{}", uuid::Uuid::new_v4()));
        fs::create_dir(&root).unwrap();
        let config = root.join("desktop.env");
        fs::write(&config, "AUTH_ENABLED=false\nDATABASE_BACKEND=sqlite\nDEFAULT_DATASOURCE=sqlite-demo\nMODEL_API_KEY=\nMETRICS_TOKEN=\n").unwrap();
        let owned = start_executable(&executable, &root, &config).unwrap();
        assert!(owned.url.starts_with("http://127.0.0.1:"));
        let ready = owned.ready_file.clone();
        assert!(ready.is_file());
        drop(owned);
        assert!(!ready.exists());
        assert!(root.starts_with(std::env::temp_dir()));
        fs::remove_dir_all(root).unwrap();
    }
}
