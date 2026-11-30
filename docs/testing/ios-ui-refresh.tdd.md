# iOS 风格前端改造验收（2026-11-29）

范围：Web/Vue 及 Windows 连接页外观。完整设计与限制见 ../design/ios-ui-refresh.md。

## 证据

- RED：旧界面没有外观切换，浏览器用例失败；before-desktop.png 保留旧界面。
- GREEN：17 单元，34 前端契约，12 桌面/外观浏览器用例通过。
- 桌面托管 Python：21 passed，1 skipped。跳过项不计通过。
- 当前安装：0.1.5，原生实际窗口显示新界面、原登录和就绪状态；连接设置哈希不变。
- HTTP CSS/JS 与构建逐字节一致；HTML 按既有同源 Meta 前缀比较。
- 实际 MySQL 聚合 HTTP 200、4 行，无模型调用；随包 SQLite 独立冒烟通过。

## 复现（项目根目录 Windows CMD）

    call npm.cmd --prefix frontend run test:unit
    call npm.cmd --prefix frontend run build
    call npm.cmd --prefix frontend run test:contracts -- --reporter=line
    node frontend\node_modules\@playwright\test\cli.js test --config desktop\playwright.config.cjs --reporter=line
    .venv\Scripts\python.exe -X utf8 -m pytest -q tests/test_desktop_web_ui.py tests/test_desktop_native_fixture.py tests/test_desktop_build.py

隔离契约运行器强制使用 UI 夹具密码；不加载真实账号密码或运行显式 opt-in 的真实后端用例。
截图仅包含合成设计数据或空白登录表单。手工检查覆盖浅色工作区、深色结果、手机图表、登录及 MCP 管理页，不声称已有像素回归基准或完整无障碍认证。

证据目录：artifacts/ios-ui-20261129/。
