# Windows 桌面客户端

QueryPilot 桌面版采用 Tauri 2 启动器和已有 Vue/FastAPI 工作台。当前验收状态以 [任务清单](desktop-client-plan.md) 为准；源代码、浏览器测试和后端 EXE 不等于完整桌面安装包已验收。

## 已构建版本怎么用

2026-11-29 当前 Windows x64 一体化版本为 **0.1.5**，安装包为 desktop/src-tauri/target/release/bundle/nsis/QueryPilot_0.1.5_x64-setup.exe。本机已覆盖安装至 D:/Applications/QueryPilot，原登录与配置路径已保留；旧版验收记录保留为历史。

1. 打开 QueryPilot，选择“启动本机服务”。
2. 选择自己的项目 `.env`，点击“启动并打开工作台”。客户端只记录文件路径；数据库和模型配置继续由此文件提供。
3. 在工作台使用原有账号登录。MySQL/Redis 等已配置服务需要事先可用；客户端不重置账号或数据库，也不替用户生成模型密钥。
4. 若已有启用工作台托管的服务，则选“连接已有服务”，填写根地址。本机允许回环 HTTP，远程使用 HTTPS。

关闭工作台会返回启动器；“停止本机服务”只停止当前客户端自己启动的后端。关闭整个启动器也会清理自有后端。CSV 在本机验收时保存至用户下载目录。当前为未签名的本地构建，干净电脑和真实业务环境验收仍待完成；不要把本机合成测试视为完整生产认证。

历史证据：0.1.3 安装后六库确定性检查 **68/68**（未调用模型）、真实 Chromium **17/17**；跨 0.1.2→0.1.3 的原生真实会话验收 **16/16**，含用户手动登录后的多轮、图表、CSV、刷新、升级、服务隔离和退出。0.1.2 的六库 12 轮真实模型 **98/98**、权限/MySQL API **38/38** 单独保留为历史证据。业务数据为本机模拟销售记录。具体复现见 [原生会话与 TLS 验收](testing/desktop-native-session-acceptance.tdd.md)、[真实链路验收](testing/desktop-live-acceptance.tdd.md) 和 [六库验收](testing/desktop-six-datasource-acceptance.tdd.md)。

## 0.1.5 外观与使用

工作台采用浅灰画布、蓝色主操作、分组圆角和统一线性图标；半透明效果集中于导航与输入区域，表格、图表和表单使用实色背景。侧栏“外观”按钮依次切换跟随系统、浅色、深色。窄屏通过菜单按钮展开导航，Esc 关闭并返回焦点；手机图表可横向滚动查看完整坐标刻度。

外观偏好保存于当前站点的本地存储，同源刷新后保留；本机后端随机端口变化时可能回到跟随系统。此限制与原生登录会话的隔离机制不同，升级后已实际确认原管理员会话和连接设置保留。

本轮 Node 单元 17、前端契约 34、桌面/外观浏览器 12 项通过，Python 桌面 21 passed/1 skipped；随包后端独立 SQLite 冒烟通过，实际 MySQL 只读聚合返回 4 行且未调用模型。浏览器契约使用合成 API，不能替代真实模型或企业业务验收。详见 [设计记录](design/ios-ui-refresh.md) 与 [验收记录](testing/ios-ui-refresh.tdd.md)。

## 两种运行方式

1. **连接已有服务**：后端由用户或管理员维护，客户端核验桌面协议后打开同源工作台。
2. **启动本机服务**：一体化构建包含 Python 后端；用户选择已有配置文件，客户端启动自己的服务，等待就绪，再打开工作台。

工作台窗口从服务的 `/workspace` 加载页面，与 `/api/v1/*` 同源，保持现有 Cookie 刷新、CSRF 和 Bearer 权限。桌面启动页不保存密码、Refresh Token、模型 Key 或数据库连接密码；它只保存模式、服务根地址和配置文件路径。

## 为现有后端启用工作台

以下命令在 **Windows CMD** 执行。先进入项目根目录：

```cmd
cd /d D:\QueryPilot
call npm.cmd --prefix frontend ci
call npm.cmd --prefix frontend run build
set "WEB_UI_DIR=%CD%\frontend\dist"
.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

`D:\QueryPilot` 替换成真实目录。保留现有 `.env` 与账号初始化流程；命令不新建管理员、不重置密码、不关闭认证，也不启动或停止其他项目的数据库。已运行的后端需在自己的启动窗口重启后才能读取新增的 `WEB_UI_DIR`。

- 工作台地址为 `http://127.0.0.1:8000/workspace`；已有 API 首页、Swagger 和接口路径继续保留。
- `GET /api/v1/desktop/manifest` 应返回 `product=query-pilot`、`desktop_protocol=1`、`web_ui_available=true`。
- `WEB_UI_DIR` 留空时沿用原独立 Vite 前端方式；桌面启动器会提示服务未启用工作台。
- 远程服务应通过 HTTPS 和根路径提供工作台；当前不支持挂载在 `/querypilot/` 等子路径。

## 预览启动页

```cmd
call npm.cmd --prefix desktop ci
call npm.cmd --prefix desktop run preview
```

浏览器打开 `http://127.0.0.1:17843`。这是界面预览，没有原生连接和进程管理权限；正式连接应从原生程序操作。

## 原生开发与构建

需要 Windows x64、Node、Rust MSVC 工具链、Visual Studio C++ Build Tools/Windows SDK 和 WebView2。本机工具链已于 2026-11-26 安装完成，无需重启；2026-11-27 实跑 Rust 原生测试 12 项通过（包含随包后端生命周期）。安装包和真实窗口验收见任务清单中的独立记录。

```cmd
call scripts\desktop\preflight.cmd
call scripts\desktop\env.cmd
call npm.cmd --prefix desktop ci
call npm.cmd --prefix desktop run dev
```

客户端连接已有服务只需桌面启动器；一体化本机模式还需随包后端：

```cmd
call scripts\desktop\build_windows.cmd
call scripts\desktop\build_windows.cmd local
```

第一条为连接已有服务的客户端，第二条包含本机后端。安装包输出至 `desktop\src-tauri\target\release\bundle\nsis\`；本轮一体化包已实际构建、安装、卸载和重装，版本/hash/证据见任务清单。不要在两种构建之间混用上一次的同名产物。

## 单独构建、验证本机后端

```cmd
.venv\Scripts\python.exe -m pip install -r requirements-desktop-build.txt
call npm.cmd --prefix frontend run build
.venv\Scripts\python.exe scripts\build_desktop_backend.py
.venv\Scripts\python.exe -X utf8 scripts\verify_desktop_backend.py --output artifacts\desktop\packaged-backend-smoke.json
```

输出为 `desktop\resources\backend\querypilot-backend\querypilot-backend.exe` **及同目录运行资源**，必须保留整个目录，不能只复制单个 EXE。白名单只加入前端构建、应用模块、依赖与三份公开 JSON 默认资源。SQLGlot 动态方言及 Oracle Thin 编译模块动态导入的加密依赖显式收集，避免源码可查而冻结包不可查。

验证脚本使用临时配置和临时 SQLite 演示数据，传入显式只读 SQL，不调用模型；检查启动、协议、同源页面、真实 SQLite 查询、父管道关闭和退出清理。报告仅代表后端 EXE 冒烟，不代表 Windows 原生窗口、新电脑或六个真实数据库已验收。

## 配置与进程规则

- 本机模式必须显式选择已有 `.env` 的完整路径；相对数据路径按该配置所在目录解释。已有数据库、策略与目录文件不覆盖。
- 认证开启但未配置 METRICS_TOKEN 时，仅为当前本机进程生成随机临时令牌，兼容原 CMD 启动方式，不改写配置、不降低校验。需要固定 Prometheus 凭据时仍应显式配置；已配置值不会被覆盖。
- 缺失时只从随包三份公开资源初始化 `data/datasources.json`、`catalog.json`、`access_policy.json`，不会导入开发者数据。
- 是否启用认证、使用哪些账号、连接哪个 MySQL/Redis、调用哪个模型，继续由该配置和既有数据库决定。数据库与模型 API 不会因安装桌面端而自动具备。
- 端口由操作系统分配，仅监听 `127.0.0.1`。只有服务完成启动才写就绪文件，内容仅含协议版本、地址及进程关系。
- 客户端保持父管道；退出或崩溃导致管道关闭时，后端请求退出。强制清理仅针对自己保存的子进程句柄，禁止按端口、进程名或全局 Docker 操作清理。
- 非敏感设置和专用日志位于 Tauri 应用数据目录下，标识为 `com.querypilot.desktop`。日志不会随代码或安装包发布；排障分享前仍需检查内容。
- WebView2 会话目录按服务隔离：远程模式使用完整源地址（含端口）的 SHA-256；本机模式使用配置文件路径的 SHA-256，避免随机端口改变导致每次重新创建会话目录。身份认证有效期及 Cookie 行为仍由原后端控制。
- 原生探针禁用重定向和环境代理，响应上限 32KB，使用系统证书信任；远程明文 HTTP、URL 内账号密码、Query Token 和任意页面路径均拒绝。
- 工作台窗口只能在选定服务源内导航，没有启动器原生命令权限；原生命令还会复核窗口标签与打包页面来源。

## 开发验证

```cmd
.venv\Scripts\python.exe -m pytest -q tests\test_desktop_web_ui.py tests\test_desktop_runtime.py tests\test_desktop_build.py
node --test desktop\tests\connection.test.mjs frontend\tests\apiBase.test.mjs
node frontend\node_modules\@playwright\test\cli.js test --config desktop\playwright.config.cjs --reporter=line
```

Playwright 使用真实生产构建和真实浏览器；原生命令、身份及查询响应为测试替身，验证界面与传输契约。原生测试使用 `cargo test --locked --manifest-path desktop\src-tauri\Cargo.toml -- --include-ignored`；其中默认忽略的生命周期测试要求先构建后端目录包，不能把跳过当作通过。

## 交付前剩余检查

原生编译、Cargo.lock、文件选择、单实例、窗口开关、合成两轮对话/图表/CSV 下载、设置重开与重装保留、随包后端 SQLite 查询、正常停止及父进程异常退出均已在本机验证。

原生 WebView2 用户登录后的三轮查询、带刻度图表、CSV、F5/升级/服务切回会话恢复、A→B 凭据隔离与退出已在本机验证；Rust 真实子进程启动故障与重试已验证（测试缩短截止时间，生产仍为 45 秒）。本机 TLS 使用单次调用内信任的测试证书，正反例 **10/10**，原生生产探针另验拒绝未受信任证书；这不代表真实远程 HTTPS 验收。真实远程服务和 [干净 Windows 安装/升级](testing/desktop-clean-windows-checklist.md) 仍待完成。六库或隔离用例不是所有功能/权限/账号组合的穷举认证。代码签名、自动更新和其他操作系统留在后续发布阶段。专项进度为 `11/12（91.7%）`，DSK-11 按完整条件仍不计完成。

CSV 使用服务器保留的成功轮次引用，不在网页或流式上下文中传递绑定参数；导出会重新校验当前权限。旧历史没有导出回执时需重新查询。重新触发成本/敏感审批的导出不会生成文件，当前没有审批后自动续跑原导出任务的能力。


## 0.1.4 依赖就绪修复

工作区使用 /ready 检查必需依赖：请求超时 4 秒，完成后间隔 5 秒再检查；依赖不可用时禁用新查询，恢复后自动恢复并保留草稿。原生入口也在桌面协议检查后验证 /ready。/health 200 仅表示进程存活。

MySQL 位于 Docker 时，须先确保 Docker Desktop 与 MySQL 容器运行。容器 unless-stopped 策略不会启动已退出的 Docker Desktop。修复验证：Node 9、Rust 21、桌面契约 6、安装后真实 API 30 项通过；后端全量 1347 passed/36 skipped。详见 [就绪修复记录](testing/desktop-readiness-recovery.tdd.md)。
