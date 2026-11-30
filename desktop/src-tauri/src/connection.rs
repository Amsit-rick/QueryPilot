use serde::{Deserialize, Serialize};
use sha2::{Digest, Sha256};
use std::{fs, path::Path, time::Duration};
use url::{Host, Url};

#[derive(Clone, Debug, Serialize, Deserialize)]
#[serde(deny_unknown_fields)]
pub struct ConnectionSettings {
    pub mode: String,
    pub server_url: String,
    pub env_file: String,
}

impl Default for ConnectionSettings {
    fn default() -> Self {
        Self {
            mode: "attach".into(),
            server_url: "http://127.0.0.1:8000".into(),
            env_file: String::new(),
        }
    }
}

pub fn profile_key(settings: &ConnectionSettings, base: &Url) -> String {
    // Cookies have no port boundary. Isolate complete remote origins, and keep
    // managed-local sessions stable when the OS assigns a new listening port.
    let identity = if settings.mode == "local" {
        format!("local\0{}", settings.env_file)
    } else {
        format!("remote\0{}", base.origin().ascii_serialization())
    };
    format!("{:x}", Sha256::digest(identity.as_bytes()))
}

pub fn service_url(value: &str) -> Result<Url, String> {
    if value.len() > 2048 {
        return Err("E_DESKTOP_URL: 服务地址过长".into());
    }
    let url = Url::parse(value.trim()).map_err(|_| "E_DESKTOP_URL: 服务地址格式不正确")?;
    let local = match url.host() {
        Some(Host::Domain(host)) => host == "localhost",
        Some(Host::Ipv4(ip)) => ip == std::net::Ipv4Addr::LOCALHOST,
        Some(Host::Ipv6(ip)) => ip.is_loopback(),
        None => false,
    };
    if !url.username().is_empty()
        || url.password().is_some()
        || url.query().is_some()
        || url.fragment().is_some()
        || !matches!(url.path(), "" | "/")
        || url.host().is_none()
        || !(url.scheme() == "https" || (url.scheme() == "http" && local))
    {
        return Err(
            "E_DESKTOP_URL: 仅允许不含账号和参数的 HTTPS 根地址，或本机回环 HTTP 地址".into(),
        );
    }
    Ok(url)
}

pub fn validate(mut settings: ConnectionSettings) -> Result<ConnectionSettings, String> {
    match settings.mode.as_str() {
        "attach" => {
            settings.server_url = service_url(&settings.server_url)?
                .origin()
                .ascii_serialization();
            settings.env_file.clear();
        }
        "local" => {
            settings.env_file = settings.env_file.trim().to_string();
            if settings.env_file.is_empty()
                || settings.env_file.len() > 4096
                || !Path::new(&settings.env_file).is_absolute()
                || settings
                    .env_file
                    .chars()
                    .any(|c| matches!(c, '\0' | '\r' | '\n'))
            {
                return Err("E_DESKTOP_CONFIG: 请选择已有的后端配置文件".into());
            }
            settings.server_url.clear();
        }
        _ => return Err("E_DESKTOP_MODE: 运行方式无效".into()),
    }
    Ok(settings)
}

pub fn load(path: &Path) -> Result<ConnectionSettings, String> {
    if !path.exists() {
        return Ok(ConnectionSettings::default());
    }
    let data = fs::read(path).map_err(|_| "E_DESKTOP_SETTINGS: 无法读取设置")?;
    if data.len() > 8192 {
        return Err("E_DESKTOP_SETTINGS: 设置文件过大".into());
    }
    let settings = serde_json::from_slice(&data).map_err(|_| "E_DESKTOP_SETTINGS: 设置格式无效")?;
    validate(settings)
}

pub fn save(path: &Path, settings: ConnectionSettings) -> Result<(), String> {
    let settings = validate(settings)?;
    let temporary = path.with_extension(format!("{}.tmp", uuid::Uuid::new_v4()));
    let result = (|| {
        let parent = path.parent().ok_or("E_DESKTOP_SETTINGS")?;
        fs::create_dir_all(parent).map_err(|_| "E_DESKTOP_SETTINGS: 无法创建设置目录")?;
        let data = serde_json::to_vec_pretty(&settings).map_err(|_| "E_DESKTOP_SETTINGS")?;
        fs::write(&temporary, data).map_err(|_| "E_DESKTOP_SETTINGS: 无法保存设置")?;
        fs::rename(&temporary, path).map_err(|_| "E_DESKTOP_SETTINGS: 无法替换设置")?;
        Ok(())
    })();
    let _ = fs::remove_file(temporary);
    result
}

#[derive(Deserialize)]
struct Manifest {
    product: String,
    desktop_protocol: u32,
    web_ui_available: bool,
    workspace_path: String,
}

pub async fn verify_service(base: &Url) -> Result<Url, String> {
    let client = reqwest::Client::builder()
        .no_proxy()
        .timeout(Duration::from_secs(6))
        .redirect(reqwest::redirect::Policy::none())
        .build()
        .map_err(|_| "E_DESKTOP_CONNECT")?;
    let endpoint = base
        .join("/api/v1/desktop/manifest")
        .map_err(|_| "E_DESKTOP_URL")?;
    let mut response = client
        .get(endpoint)
        .send()
        .await
        .map_err(|_| "E_DESKTOP_CONNECT: 无法连接服务，请确认地址、证书和后端状态")?;
    if !response.status().is_success() {
        return Err("E_DESKTOP_PROTOCOL: 服务未提供兼容的桌面协议，或发生重定向".into());
    }
    let mut body = Vec::new();
    while let Some(chunk) = response.chunk().await.map_err(|_| "E_DESKTOP_PROTOCOL")? {
        if body.len() + chunk.len() > 32768 {
            return Err("E_DESKTOP_PROTOCOL: 服务响应超出限制".into());
        }
        body.extend_from_slice(&chunk);
    }
    let manifest: Manifest =
        serde_json::from_slice(&body).map_err(|_| "E_DESKTOP_PROTOCOL: 非 QueryPilot 服务")?;
    if manifest.product != "query-pilot"
        || manifest.desktop_protocol != 1
        || manifest.workspace_path != "/workspace"
    {
        return Err("E_DESKTOP_PROTOCOL: 桌面协议不兼容".into());
    }
    if !manifest.web_ui_available {
        return Err("E_DESKTOP_WEB_UI: 服务未启用工作台，请配置 WEB_UI_DIR 并构建前端".into());
    }
    let readiness_endpoint = base.join("/ready").map_err(|_| "E_DESKTOP_URL")?;
    let mut readiness_response = client
        .get(readiness_endpoint)
        .send()
        .await
        .map_err(|_| "E_DESKTOP_NOT_READY: 无法检查服务就绪状态，请确认后端与数据库服务")?;
    if !readiness_response.status().is_success() {
        return Err("E_DESKTOP_NOT_READY: 服务依赖尚未就绪，请检查数据库服务后重试".into());
    }
    let mut readiness_body = Vec::new();
    while let Some(chunk) = readiness_response
        .chunk()
        .await
        .map_err(|_| "E_DESKTOP_NOT_READY: 无法读取就绪状态")?
    {
        if readiness_body.len() + chunk.len() > 32768 {
            return Err("E_DESKTOP_NOT_READY: 就绪响应超出限制".into());
        }
        readiness_body.extend_from_slice(&chunk);
    }
    let readiness: serde_json::Value = serde_json::from_slice(&readiness_body)
        .map_err(|_| "E_DESKTOP_NOT_READY: 就绪响应格式无效")?;
    let ready_status = matches!(
        readiness.get("status").and_then(|v| v.as_str()),
        Some("ready")
    );
    let database_available = readiness
        .pointer("/database/connected")
        .and_then(|v| v.as_bool())
        == Some(true);
    let redis_required = readiness
        .pointer("/redis/required")
        .and_then(|v| v.as_bool())
        == Some(true);
    let redis_available = readiness
        .pointer("/redis/connected")
        .and_then(|v| v.as_bool())
        == Some(true);
    if !ready_status || !database_available || (redis_required && !redis_available) {
        return Err("E_DESKTOP_NOT_READY: 服务依赖尚未就绪，请检查必需服务后重试".into());
    }
    base.join("/workspace").map_err(|_| "E_DESKTOP_URL".into())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn profiles_isolate_remote_ports_and_keep_managed_local_sessions_stable() {
        let first = Url::parse("http://127.0.0.1:4000").unwrap();
        let second = Url::parse("http://127.0.0.1:4001").unwrap();
        let mut settings = ConnectionSettings::default();
        assert_ne!(
            profile_key(&settings, &first),
            profile_key(&settings, &second)
        );
        settings.mode = "local".into();
        settings.env_file = "D:\\QueryPilot\\first.env".into();
        let key = profile_key(&settings, &first);
        assert_eq!(key.len(), 64);
        assert_eq!(key, profile_key(&settings, &second));
        settings.env_file = "D:\\QueryPilot\\second.env".into();
        assert_ne!(key, profile_key(&settings, &first));
    }

    fn probe_fixture(status: &str, headers: &str, body: &str) -> Result<Url, String> {
        probe_fixture_with_readiness(
            status,
            headers,
            body,
            "200 OK",
            "",
            r#"{"status":"ready","database":{"connected":true},"redis":{"required":false}}"#,
        )
    }

    fn probe_fixture_with_readiness(
        status: &str,
        headers: &str,
        body: &str,
        ready_status: &str,
        ready_headers: &str,
        ready_body: &str,
    ) -> Result<Url, String> {
        use std::io::{Read, Write};
        let listener = std::net::TcpListener::bind("127.0.0.1:0").unwrap();
        let url = Url::parse(&format!("http://{}", listener.local_addr().unwrap())).unwrap();
        let manifest: Option<serde_json::Value> = serde_json::from_str(body).ok();
        let needs_ready = status == "200 OK"
            && manifest.as_ref().is_some_and(|value| {
                value["product"] == "query-pilot"
                    && value["desktop_protocol"] == 1
                    && value["web_ui_available"] == true
                    && value["workspace_path"] == "/workspace"
            });
        let response = format!("HTTP/1.1 {status}\r\nContent-Length: {}\r\nContent-Type: application/json\r\nConnection: close\r\n{headers}\r\n{body}", body.len());
        let ready_response = format!("HTTP/1.1 {ready_status}\r\nContent-Length: {}\r\nContent-Type: application/json\r\nConnection: close\r\n{ready_headers}\r\n{ready_body}", ready_body.len());
        let server = std::thread::spawn(move || {
            listener.set_nonblocking(true).unwrap();
            let responses = if needs_ready {
                vec![
                    ("/api/v1/desktop/manifest", response),
                    ("/ready", ready_response),
                ]
            } else {
                vec![("/api/v1/desktop/manifest", response)]
            };
            for (path, response) in responses {
                let deadline = std::time::Instant::now() + Duration::from_secs(2);
                let accepted = loop {
                    match listener.accept() {
                        Ok(value) => break Some(value),
                        Err(error) if error.kind() == std::io::ErrorKind::WouldBlock => {
                            if std::time::Instant::now() >= deadline {
                                break None;
                            }
                            std::thread::sleep(Duration::from_millis(5));
                        }
                        Err(error) => panic!("fixture accept: {error}"),
                    }
                };
                let Some((mut stream, _)) = accepted else {
                    break;
                };
                stream.set_nonblocking(false).unwrap();
                stream
                    .set_read_timeout(Some(Duration::from_secs(3)))
                    .unwrap();
                let mut request = [0u8; 4096];
                let length = stream.read(&mut request).unwrap();
                assert!(std::str::from_utf8(&request[..length])
                    .unwrap()
                    .starts_with(&format!("GET {path} ")));
                let _ = stream.write_all(response.as_bytes());
            }
        });
        let result = tauri::async_runtime::block_on(verify_service(&url));
        server.join().unwrap();
        result
    }

    #[test]
    fn readiness_rejects_unavailable_database_despite_valid_manifest() {
        let result = probe_fixture_with_readiness(
            "200 OK",
            "",
            r#"{"product":"query-pilot","desktop_protocol":1,"web_ui_available":true,"workspace_path":"/workspace"}"#,
            "503 Service Unavailable",
            "",
            r#"{"detail":{"status":"not_ready","database":{"connected":false},"secret":"do-not-display"}}"#,
        );
        assert!(
            matches!(result, Err(message) if message.starts_with("E_DESKTOP_NOT_READY") && !message.contains("do-not-display"))
        );
    }

    #[test]
    fn readiness_rejects_redirect_and_html() {
        for (status, headers, body) in [
            (
                "302 Found",
                "Location: http://127.0.0.1:9/private\r\n",
                "private",
            ),
            ("200 OK", "", "<html>not QueryPilot readiness</html>"),
        ] {
            let result = probe_fixture_with_readiness(
                "200 OK",
                "",
                r#"{"product":"query-pilot","desktop_protocol":1,"web_ui_available":true,"workspace_path":"/workspace"}"#,
                status,
                headers,
                body,
            );
            assert!(
                matches!(result, Err(message) if message.starts_with("E_DESKTOP_NOT_READY") && !message.contains("private"))
            );
        }
    }

    #[test]
    fn readiness_rejects_oversized_or_inconsistent_payload() {
        for body in [
            format!(r#"{{"status":"ready","padding":"{}"}}"#, "x".repeat(32769)),
            r#"{"status":"ready"}"#.to_string(),
            r#"{"status":"ok","database":{"connected":true}}"#.to_string(),
            r#"{"status":"ready","database":{"connected":false}}"#.to_string(),
            r#"{"status":"ready","redis":{"required":true,"connected":false}}"#.to_string(),
        ] {
            let result = probe_fixture_with_readiness(
                "200 OK",
                "",
                r#"{"product":"query-pilot","desktop_protocol":1,"web_ui_available":true,"workspace_path":"/workspace"}"#,
                "200 OK",
                "",
                &body,
            );
            assert!(matches!(result, Err(message) if message.starts_with("E_DESKTOP_NOT_READY")));
        }
    }

    #[test]
    fn compatible_service_opens_only_its_workspace_path() {
        let target = probe_fixture("200 OK", "", r#"{"product":"query-pilot","desktop_protocol":1,"web_ui_available":true,"workspace_path":"/workspace"}"#).unwrap();
        assert_eq!(target.path(), "/workspace");
        assert_eq!(target.host_str(), Some("127.0.0.1"));
    }

    #[test]
    fn missing_web_build_has_an_actionable_error() {
        let result = probe_fixture(
            "200 OK",
            "",
            r#"{"product":"query-pilot","desktop_protocol":1,"web_ui_available":false,"workspace_path":"/workspace"}"#,
        );
        assert!(matches!(result, Err(message) if message.starts_with("E_DESKTOP_WEB_UI")));
    }

    #[test]
    fn incompatible_service_cannot_inject_a_navigation_target() {
        let result = probe_fixture(
            "200 OK",
            "",
            r#"{"product":"query-pilot","desktop_protocol":1,"web_ui_available":true,"workspace_path":"https://other.example/secret"}"#,
        );
        assert!(
            matches!(result, Err(message) if message.starts_with("E_DESKTOP_PROTOCOL") && !message.contains("secret"))
        );
    }

    #[test]
    fn redirects_are_rejected_without_contacting_the_destination() {
        let result = probe_fixture(
            "302 Found",
            "Location: http://127.0.0.1:9/private\r\n",
            "server-private-body",
        );
        assert!(
            matches!(result, Err(message) if message.starts_with("E_DESKTOP_PROTOCOL") && !message.contains("private"))
        );
    }

    #[test]
    fn oversized_manifest_is_rejected() {
        let result = probe_fixture("200 OK", "", &"x".repeat(32769));
        assert!(matches!(result, Err(message) if message.starts_with("E_DESKTOP_PROTOCOL")));
    }

    #[test]
    fn validates_origins_without_credentials_or_remote_plaintext() {
        for value in [
            "http://127.0.0.1:8000",
            "http://localhost:8000",
            "https://query.example.com",
        ] {
            assert!(service_url(value).is_ok());
        }
        for value in [
            "file:///tmp/test",
            "http://example.com",
            "https://a:b@example.com",
            "https://example.com/workspace",
            "https://example.com?token=x",
        ] {
            assert!(service_url(value).is_err());
        }
    }
    #[test]
    fn rejects_unknown_secret_fields_and_normalizes_settings() {
        assert!(serde_json::from_str::<ConnectionSettings>(r#"{"mode":"attach","server_url":"https://example.com","env_file":"","password":"secret"}"#).is_err());
        let value = validate(ConnectionSettings {
            mode: "attach".into(),
            server_url: "https://example.com/".into(),
            env_file: "discard".into(),
        })
        .unwrap();
        assert_eq!(value.server_url, "https://example.com");
        assert!(value.env_file.is_empty());
    }

    #[test]
    fn persists_only_non_sensitive_settings_and_rejects_corrupt_data() {
        let root =
            std::env::temp_dir().join(format!("querypilot-settings-{}", uuid::Uuid::new_v4()));
        let path = root.join("connection.json");
        assert_eq!(load(&path).unwrap().mode, "attach");
        save(&path, ConnectionSettings::default()).unwrap();
        assert_eq!(load(&path).unwrap().server_url, "http://127.0.0.1:8000");
        let changed = ConnectionSettings {
            mode: "attach".into(),
            server_url: "https://query.example.com".into(),
            env_file: String::new(),
        };
        save(&path, changed).unwrap();
        assert_eq!(load(&path).unwrap().server_url, "https://query.example.com");
        let value: serde_json::Value = serde_json::from_slice(&fs::read(&path).unwrap()).unwrap();
        assert_eq!(value.as_object().unwrap().len(), 3);
        fs::write(&path, b"not-json").unwrap();
        assert!(load(&path).is_err());
        fs::remove_file(path).unwrap();
        fs::remove_dir(root).unwrap();
    }
}
