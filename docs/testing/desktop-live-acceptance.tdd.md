# 桌面 0.1.1：真实链路、权限与导出验收

日期：2026-11-27。专项清单：[desktop-client-plan.md](../desktop-client-plan.md)。本轮覆盖下一阶段第 1～3 项：真实运行环境、NL2SQL 全链路、权限与审批。

## 环境与证据等级

- 已安装的 Windows x64 客户端 `0.1.1` 实际启动随包后端，使用项目原 `.env`，保持 `AUTH_ENABLED=true`。
- 真实 MySQL 8.4、真实既有管理员账号、真实 DeepSeek `deepseek-chat` 调用；业务数据是本机既有的 48 条模拟销售记录，不是企业生产数据。
- 当前原配置使用 bounded runtime、内存状态和 inline 导出；Redis 并非本轮运行依赖。Worker 的治理入口有单元回归，不表述为真实 Redis 队列验收。
- API 验收 **38/38**；真实 Chromium 页面验收 **16/16**，没有 API Mock。Chromium 登录和 Cookie 验证不能代替原生 WebView2 人工登录后验收；原生窗口已启动至登录页。

## RED：实际复现的缺陷

| 问题 | 修复前证据 | 根因 |
|---|---|---|
| 原配置无法启动桌面后端 | 启动页显示 `E_DESKTOP_BACKEND_START`，配置校验只剩缺少 METRICS_TOKEN | CMD 入口提供临时令牌，桌面入口未处理 |
| 逐行条件被错误移动到 HAVING | “销售额不低于 4000 的销售记录，按区域统计笔数及合计”生成 `HAVING SUM(amount) >= :min_total` | Prompt 没有明确区分原始记录条件与聚合后条件 |
| 追问丢失金额条件和笔数指标 | 第二轮只剩按区域 SUM，无上一轮阈值及 COUNT | 上一轮 ORDER BY 的输出别名 `total_amount` 被当作未授权物理字段，整个历史轮次被过滤 |
| 导出绕过行范围和脱敏 | 临时 analyst 页面查询只返回华东 1 行，CSV 返回 4 个区域；姓名查询是 `***`，CSV 是原值 | API/Worker 直接执行 SQL，没有复用完整受治理查询链路 |
| 参数化查询及非默认数据源导出不一致 | 前端仅提交 question、sql，遗漏数据源和绑定参数 | 成功结果、流式传输、历史恢复与导出契约没有闭合 |

失败证据保留在被 Git 忽略的 `artifacts/desktop-live-20261127/`。导出前后对照只记录行数和通过布尔值，不把原姓名、账号密码、Token 或模型 Key 写入公开文档。

## GREEN：改造内容

1. **本机入口**：缺失指标令牌时用 `secrets.token_urlsafe` 生成进程内令牌，不写 `.env`、不输出令牌、不关闭认证、不覆盖显式配置。普通生产校验仍保留。
2. **查询语义**：共享 Prompt 升到 `sql-generator-v3`，区分 WHERE/HAVING，要求追问保留未撤销口径。没有用字符串规则篡改已生成 SQL，也不宣称 Prompt 能保证所有业务逻辑正确。
3. **上下文授权**：只将 SELECT 级 ORDER BY 对当前输出别名的引用从物理列集合中排除；投影中的真实字段仍校验。GROUP BY 名称冲突和未知物理列继续保守拒绝；历史原始 SQL、参数值和结果行仍不进入 Prompt。
4. **导出治理**：inline 和 Worker 共用 `execute_export_query`，执行时重新加载当前账号，检查停用/租户/角色，再复用 QueryApplicationService 完成表字段、行范围、脱敏、成本、审批和审计。需要审批或查询被拒绝时不生成文件；错误只保存稳定码。
5. **导出引用**：成功结果在服务器内部保存 `_export_execution` 回执；前端仅提交任务和轮次引用，服务端复核 owner/tenant，读取对应 SQL/绑定参数/数据源，再重新治理。任务详情和会话响应隐藏私有回执；NDJSON 的 params 过滤规则保持原样。
6. **兼容方式**：显式 SQL 导出入口继续保留并经过同样的治理。引用模式不能同时覆盖 SQL、参数或数据源。旧记录没有回执时要求重新查询，避免猜测参数或落到错误数据库。

## 安装版真实验收

API **38 项全部通过**，包括：

- 原管理员登录、未登录拒绝、数据库就绪、MySQL 查询账号仅 SELECT/USAGE 授权。
- 逐行筛选、聚合筛选、两种筛选组合、保留口径的追问；每次与独立只读参考 SQL 的最终结果比较。参考结果必须非空，避免空集造成虚假的一致。
- viewer 的数据源/表/字段/SELECT * /管理/导出限制，analyst 的区域范围与姓名脱敏（含 CSV）。
- 跨账号与跨租户任务/下载隔离；注入载荷保持为绑定的字符串值；DELETE 与多语句拒绝。
- 审批前无结果、viewer 不可审批、管理员批准执行、重复审批拒绝、任务完成和审计关联。
- 业务表记录数未变；临时账号全部清理，原有 3 个账号保留，未重置密码或放宽权限。

真实浏览器 **16 项全部通过**，包括：登录、Secure/HttpOnly Cookie、无 Token Web Storage、CSRF 反例、两轮 NDJSON、供应商用量回执、图表、参数化结果引用导出、CSV 实际内容、刷新续期/两轮恢复、恢复后再次导出、退出后不自动登录。

浏览器测试不录制认证 trace/video/storage-state，不截取密码页；仅保存登录后的模拟业务页面和 CSV。对已消费的 NDJSON 不依赖 CDP 响应体缓存，而是联合断言实际渲染与同一真实任务的持久化结果。

## 回归、复现与交付

- 后端全量：**1339 passed, 36 skipped, 1 warning**。跳过未计入通过；warning 为既有 TestClient Cookie 用法弃用。
- Rust：**12 passed, 0 ignored**；桌面 Playwright 契约：**5 passed**；SQL 安全语料：**33/33**。
- 前端生产构建、依赖检查、受治理结构检查和空白检查通过。
- 当前一体化安装包：`desktop/src-tauri/target/release/bundle/nsis/QueryPilot_0.1.1_x64-setup.exe`，**50,191,096 字节**。
- 安装包 SHA-256：`3847dd61f4c4ce3752225b386ba5919b7864c4ac7a15d4a23863803425b60966`。
- 已覆盖安装至 D 盘，版本 `0.1.1`，原连接设置保留。安装目录文件检查无 `.env`、业务数据库、日志、面试资料或 QA 夹具。

在项目根目录的 Windows CMD 运行（客户端必须已启动本机后端）：

```cmd
for %F in ("%APPDATA%\com.querypilot.desktop\ready-*.json") do .venv\Scripts\python.exe -X utf8 scripts\verify_desktop_live.py --ready-file "%~fF" --output artifacts\desktop-live\installed-live.json
for %F in ("%APPDATA%\com.querypilot.desktop\ready-*.json") do node desktop\tests\real_browser_acceptance.mjs --ready-file "%~fF" --output artifacts\desktop-live\installed-browser.json
```

第一条会调用已配置模型并创建、清理自己生成的临时账号；仅在自己的本地演示实例运行。`--skip-model` 可以跳过模型调用，不能把跳过项记录为模型通过。不要把口令写入命令行参数或报告。

本地证据：`installed-live.json`、`installed-browser.json`、`package-v0.1.1.json`、`pytest-final.log`、`sql-security.json`、`real-workspace.png`、`real-ui-export.csv`，均位于 `artifacts/desktop-live-20261127/`。

## 未完成的验收与明确边界

0.1.1 当轮原生 WebView2 手动登录后完整交互、跨服务原生会话隔离、六库、HTTPS、启动超时和干净电脑待验收。0.1.2 后续已完成所选六库矩阵与启动故障，详见 [续轮验收](desktop-six-datasource-acceptance.tdd.md)；其余仍待验收。成本/敏感门禁再次要求审批的导出会失败关闭，尚未实现“审批后自动续跑原导出任务”。没有启用自动签名/更新，也未提交或推送 GitHub。专项维持 **11/12（91.7%）**。
