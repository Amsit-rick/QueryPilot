# 桌面六库与启动故障验收

日期：2026-11-27。接续 [真实账号与模型验收](desktop-live-acceptance.tdd.md)。

## 验收约束

- 连接安装目录中的冻结后端，不能用源码测试代替安装版验收。
- 使用既有管理员；认证信息仅在内存中，不重置账号、角色、密码或全局权限。
- 测试只读查询；审批需要时通过原审批接口，不能绕开成本或权限门禁。
- 独立只读参考 SQL 比较最终结果，保留重复行、金额精度和空值差异；日期只在指定日期列归一化。
- 业务数据为本机生成的模拟数据，不代表生产准确率。六库统一的是 sales 分析口径，不强求物理 Schema 一致。

## 先失败的证据

首轮安装版矩阵 `six-databases-before.json`：**55 passed / 13 failed**，未调用模型。

1. MySQL/PostgreSQL 的 `schema-details` 返回 502。应用源码中共享 `schema_details` 使用 `GatewayRelationship`、`GatewaySchemaDetails` 但漏导入；新增两种 Gateway 的允许关系/内部表过滤测试，修复前均出现 NameError。
2. Oracle 源码连接正常、冻结后端连接失败。限定诊断只记录异常类型、源码位置与模块名，发现 `OracleGateway.default_connect` 抛 NotSupportedError。显式收集 Oracle Thin 编译实现动态导入的 cryptography 模块后，新的冻结后端连接和关系元数据读取均通过；不是关闭 TLS 或改用高权账号。
3. ClickHouse 实际为 51 条、6 个自然月，其他五库为 48 条、12 个自然月。初始化脚本中全表 UPDATE 重写日期，并逐条补回旧示例数据。先增加“不得改写现有日期、只在空表一次性种入三条示例”的失败测试，再修复初始化行为。
4. Oracle Windows 服务虽显示 Running，监听器仍拒绝连接，错误码为 ORA-12518；仅重启本项目监听器并重新注册服务后恢复。记录的是本次观测和恢复步骤，未据此认定所有 ORA-12518 都是同一根因。
5. 修复连接后首轮模型矩阵 **96/98**。逐行比较进一步发现 Oracle 保留区 region 为“鍗庝笢”等乱码，金额与日期一致；SQL*Plus 子进程未明确声明输入编码与 NLS_LANG。新增失败测试后，固定管道 `encoding=utf-8` 与子进程 `.AL32UTF8`，不改父进程或系统全局配置。备份 48 条原记录并逐项验证可逆编码映射后，仅更正 region。customers 本身中文正常，未修改。由此说明非空参考结果、跨库逐值比较不能被 HTTP 200 或总金额相同替代。

ClickHouse 修复前备份完整 sales；只有在 48 条保留区数据的 ID/区域/金额与基准一致、额外 3 条与已知旧夹具逐项相符时才继续。恢复保留区日期、移除这 3 条已备份旧夹具。没有清空 sales 或重建数据卷。固定后的初始化连续运行两次，48 条数据逐值不变；另建唯一临时数据库验证空库首次种数及重跑，最终删除该测试库。

## 可复现脚本

Windows CMD，在项目根目录运行；必须选择当前客户端实际生成且仍存活的 ready 文件，不使用历史报告快照冒充活服务：

```cmd
.venv\Scripts\python.exe -X utf8 scripts\verify_desktop_datasources.py --ready-file "实际ready文件完整路径" --output artifacts\desktop-live\six-databases.json
```

默认使用已配置模型，每库执行两轮，会产生模型费用。加 `--skip-model` 只验证确定性链路，报告会明确 `model_enabled=false`，不能将其记作真实模型验收。

每库覆盖连接、Schema、关系详情、逐行快照、命名参数、注入字符串保持字面量、原生月度聚合、基于真实字段的 JOIN、写语句拒绝、多语句拒绝；模型模式再验首问、追问、两轮会话、供应商 Token 回执和轮次引用 CSV，并复核测试前后业务数据不变。六库最终 sales 快照还须互相一致。

## 启动故障

Rust 的私有 `wait_for_ready` 允许测试缩短截止时间，生产调用仍固定为 45 秒；没有新增任意命令、EXE 路径或超时的原生公开接口。

真实子进程夹具覆盖：不就绪超时、提前退出、损坏 JSON、超过 4096 字节的 ready、错误进程身份、非本机地址。每次验证失败清理 ready/自有进程、另一个子进程仍存活、同一状态目录随后可重新就绪。夹具只存在于 Rust 测试构建。

最终安装版结果、包版本和校验值见文末验收记录；没有实际完成的原生登录、HTTPS 或新电脑验证不能勾选。

## 0.1.2 最终验收记录

- 当前一体化包 **0.1.2**：`desktop/src-tauri/target/release/bundle/nsis/QueryPilot_0.1.2_x64-setup.exe`，**50,201,351 字节**（约 47.88 MiB）。
- 安装包 SHA-256：`5c51b98dd2678aa42f051c8c0f97edc7c71714003087baf6b666589f53a6ad80`。
- 覆盖升级本机 D 盘目录，退出码 0；连接设置文件 SHA-256 升级前后不变。安装版主程序 hash：`b71516f1a634e28fd2587e0e857cd1d72ccae08685730aab7e48679b7c73b2d7`；后端 hash：`c33d35d09e57d8abe817fc47c5467626821ef0060e0e79860f0467c96e98a827`。
- release 主程序与安装后的主程序同长度，仅 Tauri bundle-type 标记的 3 字节不同（`UNK` / `NSS`）；不得将此与内容完全一致混为一谈。安装后端与后端目录构建的 hash 一致。安装目录文件名检查无配置、业务库、日志、面试资料或 QA 夹具，不宣称这是完整供应链审计。
- 原生启动器实际点击启动，安装后端 PID/镜像路径/父子关系与 ready 一致，工作台窗口已打开。原生真实登录后交互仍待人工操作；后面的 Chromium 不替代该项。
- **安装版六库矩阵 98/98**：SQLite、MySQL、PostgreSQL、Oracle、SQL Server、ClickHouse；包含 **12 轮真实 DeepSeek 查询**。每库两轮模型结果与独立只读 SQL 对比，最终六库 sales 的 ID/中文区域/金额/日期逐值一致，均为 48 条、12 个月。
- 这 12 轮记录 **23,977 Token**，按项目现有定价配置估算 **¥0.02971952**；为供应商 Token 回执加本地估价，不是官方账单，且不包括修复前失败轮次或其他回归调用。
- 升级后真实权限/MySQL API **38/38**、真实 Chromium **16/16**、桌面浏览器契约 **5/5**。原有账号 3 个，临时 QA 账号 0，查询测试前后销售记录不变。
- 全量后端 **1345 passed, 36 skipped, 1 warning**；Rust **18 passed, 0 ignored**（显式运行随包后端与私有子进程夹具）；Node 地址/来源测试 **6/6**；SQL 安全语料 **33/33**。依赖、结构、格式和空白检查通过。跳过项未计入通过，语料不是全体攻击覆盖率。
- 证据根目录 `artifacts/desktop-live-20261127/`：`installed-v0.1.2-six-databases-final.json`、`package-v0.1.2.json`、`pytest-v0.1.2-final.log`、`rust-v0.1.2.log`、两库修复前备份及修复报告；`v0.1.2/` 内保存升级后权限、Chromium 与最终账号/数据检查。前两轮失败报告保留，没有覆盖为成功。
- 未 commit/push。专项仍 **11/12（91.7%）**：DSK-11 尚缺原生真实登录后交互、跨服务原生会话、远程 HTTPS、干净 Windows 电脑验收。审批后自动续跑原导出任务、签名/自动更新仍为既有边界或后续事项。

后续状态：0.1.3 已补原生真实会话与本次服务隔离，详见 [原生会话与 TLS 验收](desktop-native-session-acceptance.tdd.md)；上文保留 0.1.2 当轮的验收边界。


## 2026-11-27：0.1.4 原容器恢复后复核

启动既有 PostgreSQL、SQL Server 和 ClickHouse 容器，未重建或重新导入数据。通过当前安装的 0.1.4 后端完成六库 **68/68 passed、0 failed**；使用显式 SQL、未调用模型。SQLite、MySQL、PostgreSQL、Oracle、SQL Server、ClickHouse 均通过连接、Schema、参数绑定、聚合、JOIN、安全拒绝和数据保留检查；六库演示数据一致。

证据：artifacts/datasource-start-recheck-20261127/installed-six-datasource-check.json。该结果是本机真实实例的固定只读用例验收，不代表自然语言查询准确率、生产数据验收或新电脑验证。
