# 桌面端依赖就绪与恢复修复

日期：2026-11-27。目标版本：0.1.4。本文件区分源码测试、当前进程恢复与新安装包验收。

## 根因

1. Docker Desktop 的 Linux 引擎停止，原本的 MySQL 容器不可达，配置地址为本机 3307。
2. Docker 恢复后，原 MySQL 容器仍处于停止状态；原开发 Compose 没有容器重启策略。
3. App 原来只请求一次 /health；该接口是存活检查，数据库断开时仍可返回 200。
4. 原生启动入口只验证 desktop manifest，没有检查必需依赖。因此界面或入口可能误报可用。
5. /ready 的 503 判断正确；当前部署配置不要求 Redis，不能将其未启动当成故障。

## 最小修复

- 保留 /ready 503、认证、权限、SQL AST 校验和只读 Gateway。
- 前端读取 /ready，严格要求 status=ready 且 database.connected=true；需要 Redis 时也检查其连通性。
- 每次请求最多 4 秒，前一请求完成后 5 秒再检查；不存在重叠轮询。卸载时取消请求和定时器，丢弃过期响应。
- 未就绪时禁用新查询，覆盖按钮和 Ctrl+Enter；已有输入保留，正在执行查询的取消入口保留。
- 原生入口先验证 manifest，再以既有的无代理、拒绝重定向和 6 秒超时客户端请求 /ready；响应最多 32 KiB，只显示受控错误。
- 只对标签与 3307 映射匹配的原项目 MySQL 容器设置 unless-stopped；保留原卷，不初始化、不重新导入数据。

## RED 与 GREEN

- 前端旧 App 未接入就绪监控时复现失败；补充缺少数据库状态及误用 status=ok 的反例后，再次 RED，严格实现后 9/9 通过。
- 原生旧入口对有效 manifest 后的依赖 503、重定向/HTML、超大/不一致响应错误放行，3 个新增测试 RED；修复后原生全量 21/21 通过。
- Windows 非阻塞监听器接受的连接会继承非阻塞状态，最初夹具出现 WouldBlock。仅对夹具接收的 socket 恢复阻塞模式，保留读取超时；不是关闭生产超时或重试掩盖失败。

## 本轮已验证结果

| 证据 | 结果 | 边界 |
|---|---|---|
| 就绪监控 Node 测试 | 9 passed | 包含 503、超时、恢复、重复 start、取消与过期结果 |
| 原生 Rust 全量 | 21 passed | 含随包后端子进程生命周期；恢复租约等后端机制另有测试 |
| 桌面 Playwright 契约 | 6 passed | 原生命令及故障 API 为明确夹具；包含未就绪禁用、恢复、保留草稿 |
| 后端 pytest 全量 | 1347 passed, 36 skipped, 1 warning | 跳过项目未算通过；warning 为既有 Cookie 测试弃用提醒 |
| SQL 安全固定语料 | 33/33 | 不等于全体 SQL 攻击拦截率 |
| 实际旧安装服务恢复 | /ready 200 | 原 MySQL 恢复，原生客户端仍处于已登录状态 |
| 实际参数化只读查询 | HTTP 200，3 行华东数据 | 原 MySQL 模拟销售数据；未调用模型 |
| 0.1.4 安装后真实 API | 30/30 passed，未调用模型 | 实际 MySQL、角色、参数绑定、审批、导出及审计 |
| 0.1.4 原生工作区 | 已打开，登录保留，显示就绪 | 实际截图及可访问性观察，非浏览器 Mock |
| 数据保留 | 原 48 行模拟销售数据、3 个用户 | 只清理验收脚本自己创建的临时用户 |
| 已安装及 HTTP 静态资源 | JS/CSS 与新构建一致 | HTML 额外包含既有同源 API Meta，不作原始文件哈希误比 |

## 复现命令

在项目根目录的 Windows CMD 中执行：

    call npm.cmd --prefix frontend run test:readiness
    call scripts\desktop\env.cmd
    cargo test --locked --manifest-path desktop\src-tauri\Cargo.toml -- --include-ignored
    node frontend\node_modules\@playwright\test\cli.js test --config desktop\playwright.config.cjs --reporter=line
    .venv\Scripts\python.exe -X utf8 -m pytest -q
    .venv\Scripts\python.exe -X utf8 scripts\evaluate_sql_security.py --report artifacts\readiness-repair-20261127\sql-security.json

详细日志位于 artifacts/readiness-repair-20261127/。早期 RED、Windows 夹具失败和最终 GREEN 分别记录；最终全量以 native-green.log 为准。

## 运行边界

MySQL 位于 Docker 时，正常运行仍要求 Docker Desktop 引擎可用。unless-stopped 不会自动启动已经退出的 Docker Desktop，也不会取消用户手动停止容器的决定。客户端无法在数据库关闭时继续查询其数据；本次修复保证状态真实、拒绝新查询、依赖恢复后恢复入口。

本轮没有采购云资源或进行远程部署。桌面总计划仍为 11/12（91.7%），真实远程 HTTPS 与干净第二台 Windows 电脑验收尚未完成。

## 安装与交付结果

0.1.4 已覆盖安装到 D:/Applications/QueryPilot；配置路径和原生登录会话保留。客户端已启动，实际 /ready 返回 200。安装包 SHA-256：6ba2e8e2c77ffa6fd9bae8b2d76fe33acb89bf9dcb293910c2f910a066d1a59d。

交付 ZIP：%USERPROFILE%\Desktop\QueryPilot-Desktop-0.1.4-Windows-x64.zip；严格只有安装器、两份说明和 SHA256SUMS 四项。未打包配置、密钥、业务库或账号数据。

验证踩坑：Tauri 打包会把二进制中的 __TAURI_BUNDLE_TYPE_VAR_UNK 改为 __TAURI_BUNDLE_TYPE_VAR_NSS，安装后程序和未打包 release 文件因此有 3 个预期字节差异。已核对其余字节完全一致，并记录安装程序自身哈希；没有忽略任意二进制差异。HTTP HTML 会增加既有同源 Meta，故按该固定前缀与源 HTML 比较，JS/CSS 继续逐字节比较。

最终机器报告：artifacts/readiness-repair-20261127/repair-report.json。安装后的真实验收报告与交付清单位于同目录及 artifacts/desktop-delivery/v0.1.4-delivery.json。没有重新声称完成六库真实模型、公网或第二台电脑验收。
