# Windows 桌面客户端首轮开发与证据

日期：2026-11-26。计划：[desktop-client-plan.md](../desktop-client-plan.md)。

## RED

- 新增桌面 Web UI 测试后，因缺少 `app.desktop_web_ui` 收集失败。
- 新增本机运行入口测试后，因缺少 `app.desktop_runtime` 收集失败。
- 真实 Windows Python 子进程测试发现 `Popen.pid` 与就绪文件服务 PID 不同；Windows venv 启动器中间层使按启动 PID 判断/清理不可靠。
- 浏览器首轮失败为测试定位写成了不存在的“开始查询”，按现有可访问名称“执行查询”修正。图表默认条形图采用 HTML，测试改为实际选择竖向柱状图后验证 SVG；没有为满足测试改变原图表实现。
- 首轮冻结 EXE 能启动和提供工作台，但查询返回 `E_AGENT_POSTPROCESS`。源码控制实验通过；既有阶段 trace 定位 `schema_retrieve`，显式诊断仅记录异常类型、代码行和缺失模块名，查实漏收 `sqlglot.dialects.sqlite`。

## GREEN

- 可选 `WEB_UI_DIR` 同源工作台，桌面协议 v1，保留原 API 顺序和 404，资源路径/敏感文件/符号链接逃逸拒绝；未配置时不改变原网页使用方式。
- 服务托管页面通过固定 meta 标记选择同源 API；保留原 Vite 开发代理和非托管构建配置。
- 启动页包含两种模式、原生文件选择入口、就绪/错误/重试状态；没有桌面 API 的浏览器明确显示预览。
- Tauri 源码限制调用窗口标签和打包页面来源；工作台无 capability，导航限制同源；连接 URL 拒绝凭据、参数、非回环 HTTP 和页面路径；探针限制超时、重定向、代理和响应大小。Rust 部分尚未编译/运行，不能据源码判定原生验收通过。
- 本机入口显式配置、回环随机端口、原子就绪文件；父管道关闭后请求退出。配置相对路径沿用配置目录，仅初始化缺失的公开 JSON，保留已有数据。
- 白名单 PyInstaller 构建显式收集 SQLGlot 方言；加入原子失败报告，避免旧通过结果掩盖失败。目录包不包含私有配置和开发数据。

## 执行命令与最终结果（Windows CMD）

```cmd
.venv\Scripts\python.exe -m pytest -q tests/test_desktop_web_ui.py tests/test_desktop_runtime.py tests/test_desktop_build.py tests/test_auth_api.py tests/test_jwt_auth.py tests/test_policy.py tests/test_query_streaming.py tests/test_query_stream_resume.py tests/test_api.py
node --test desktop/tests/connection.test.mjs frontend/tests/apiBase.test.mjs
node frontend/node_modules/@playwright/test/cli.js test --config desktop/playwright.config.cjs --reporter=line
npm.cmd --prefix frontend run build
.venv\Scripts\python.exe scripts/build_desktop_backend.py
.venv\Scripts\python.exe -X utf8 scripts/verify_desktop_backend.py --output artifacts/desktop/packaged-backend-smoke.json
```

- Python：`121 passed, 1 skipped, 1 warning`；跳过项为 Windows 符号链接权限，warning 为既有 Cookie 测试弃用提醒。
- Node：`6 passed`。Playwright：`5 passed`，浏览器已检查启动页截图。
- 前端：`85 modules transformed`，生产构建成功。
- 后端 EXE：PyInstaller `6.22.3`，7 项冒烟检查通过，参数化只读查询返回 2 行，写 SQL 被 `E_READONLY_VIOLATION` 拒绝，无真实模型调用。
- 后端 EXE SHA-256：`a66c26353ec0a656cf0885563e338a251b0a6a369ebad5f9c2dfe8e3d5a5fa1e`。文件需连同同目录资源使用。
- 项目结构检查、`pip check`、`git diff --check` 通过；仅存在原有 LF/CRLF 提示。

## 未通过或未执行

Tauri CLI 实际检测：缺少 Rust、Cargo、Visual Studio C++/Windows SDK。原生 `tauri build --no-bundle` 在 `cargo metadata` 阶段报 program not found。当前会话非管理员提升，未执行系统级安装。

因此 Rust 测试、原生窗口、原生设置与进程管理、完整 NSIS 安装包、真实桌面 Cookie/Blob 下载、真实六库、不同 Windows 电脑安装验收均未标为通过。Playwright 的原生命令与业务响应为测试替身；后端 EXE 验收仅使用临时 SQLite 合成演示和显式 SQL。

## 2026-11-27 原生补验（替代上述环境阻塞状态）

工具链按用户授权安装完成：Rust/Cargo 1.100.0、MSVC Build Tools 2022、Windows SDK 10.0.26100.0；安装器确认完整、可启动且无需重启。执行：

```cmd
call scripts\desktop\env.cmd
call scripts\desktop\preflight.cmd
cargo test --locked --manifest-path desktop\src-tauri\Cargo.toml -- --include-ignored
cargo fmt --manifest-path desktop\src-tauri\Cargo.toml -- --check
npm.cmd --prefix desktop run build -- --config src-tauri\tauri.local.conf.json
```

- Rust **12 passed, 0 ignored**。测试覆盖固定来源、URL、严格设置及替换保存、远程端口 profile 隔离、本机随机端口 profile 稳定、协议/重定向/响应大小，以及实际随包子进程的就绪与退出。
- Release EXE 与 NSIS 一体化安装包实际生成；包约 **47.87 MiB**。包和已安装文件 SHA-256 与 [任务清单](../desktop-client-plan.md) 一致。
- 实际在 D 盘安装、卸载、重装，三次返回码均为 0；卸载不勾选删除用户数据，重装后的启动器仍恢复之前的非敏感设置。单实例第二次启动返回 0，保留原进程。
- 使用 Windows 原生 UI 自动化验证打包启动页、原生配置选择器、独立工作台、同一 task 两轮对话、柱状图及轴刻度、F5 后两轮恢复、CSV 下载文件实际中文内容。UI 服务为 `desktop/tests/native_fixture.py`，身份、数据源和回答都明确标记合成；测试夹具不打包到交付目录。
- 安装后的客户端实际从 `backend/querypilot-backend.exe` 启动服务，使用隔离临时 `.env` 和真实 SQLite，参数化 SELECT 返回 2 行，DELETE 被 `E_READONLY_VIOLATION` 拒绝。没有实际模型调用。
- 原生停止、正常退出以及强制终止自己保存的客户端 PID 后，实际后端进程均退出，监听端口和 ready 文件均清除。未使用按进程名/端口或全局容器清理。
- 当轮分别执行桌面 Python **27 passed, 1 skipped**、认证/权限/查询/流式 **96 passed, 1 warning**、Node **6 passed**、Playwright **5 passed**；pip check、Rust fmt 和受治理结构检查通过。跳过和 warning 与首轮相同。
- 本机临时夹具已停止，临时 CSV 移入忽略的 `artifacts/desktop/native-download.csv`。交付端恢复到已有项目 `.env` 的路径，仅设置路径，不读取、复制或改写其内容。

本地证据：`artifacts/desktop/native-validation.json`、`installed-backend-smoke.json`、`native-crash-cleanup.json`。真实账号登录和 Cookie 续期、远程 HTTPS、真实六库及独立干净电脑仍未验收。DSK-11 保持部分完成，专项为 **11/12（91.7%）**，不表述为完整生产可用。
