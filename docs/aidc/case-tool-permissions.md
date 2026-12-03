# 案件工具权限与验收

每次模型请求之前，AIDC 根据当前租户、工单、执行请求、员工身份、员工发布版本及案件状态生成工具清单。升级前已经发布的员工也走这条路径。发布版本本身保留，便于追溯。进入执行时会清除宿主和 Agent Core 自动注册的额外工具。真实模型接口以及可重复测试接口收到的清单见同目录的 `case-tool-acceptance.json`。

| 用途 | 模型获得的接口 | 权限生效位置 |
| --- | --- | --- |
| 派工 | `delegate_task` | 活动案件总控，可派给本案团队 |
| 看委托或归档追问 | `read_case_input` | 当前请求绑定的单个案件。归档后仅提供本工具 |
| 查经验 | `read_case_experience` | 工具参数列出该员工发布版本绑定的 Skill 和知识引用，读取不可变版本，成功读取进入 Web 轨迹 |
| 查现场 | `read_site_evidence` | 案件和员工获授权的读取绑定，调用时重新检查。独立复验需要操作之后的新回执 |
| 提议跑命令 | `request_sandbox_command` | ADX 绑定限定目标沙箱和被授权员工。审批人进入现场 Edit，核对命令和目标后批准。业务进程从不执行该命令 |
| 交付附件 | `deliver_case_attachment` | 活动子任务可直接交付 Markdown 或 Base64 文件内容，每份最多 256 KiB。记录实际字节、交付人和 SHA-256，在工单报告中下载 |

### 一条命令如何执行

站点管理员在 ADX 连接器配置中声明 `provider_kind: adx`，将操作的 `scope` 与 `arguments.environment_id` 固定为同一沙箱，声明员工和案件范围，`action_id_argument` 设为 `command_id`。固定命令填入 `arguments.command`，允许员工拟写命令时使用 `command_mode: proposed`。二者的审批都绑定实际内容。自拟命令同时提交 `expected`，站点通过 `verification.expected_path` 指定独立回执中要逐字比较的字段。自拟命令须由另一名有审批权的值班人批准。

执行器把获准命令交给站点 MCP，后者通过 ADX SDK 在指定环境内执行并返回命令编号、状态和退出码。已知失败会留下结果并通知提案员工。结果不确定时，用同一沙箱及原命令编号调用 `command_status` 只读对账。已下发的命令不会因对账重新运行。

站点 MCP 参考实现是 `deploy/aidc/adx_commands_mcp.py`，在能访问 ADX 的独立进程中运行，需要安装与现场版本匹配的 `adx_environment` SDK 和 MCP。其环境变量为 `AIDC_ADX_ADDRESS`、`AIDC_ADX_ENVIRONMENT` 和 `AIDC_ADX_TOKEN_FILE`。站点私有 CA 通过 `SSL_CERT_FILE` 指定。客户端开启 TLS 验证。凭据由连接器读取。

### 如何复查

1. 保留修复前版本 `92aa8e7` 的独立 checkout，在新旧 checkout 的 `web` 目录各执行 `npm ci && npm run build`。准备安装项目依赖的 Python 环境，以及新建并授权给测试的 ADX 沙箱。
2. 在当前仓库执行以下命令。连接器文件只包含本机 MCP 启动或连接参数，凭据用环境变量或文件引用。用项目浏览器测试已有的 Playwright 环境和 Chromium。测试使用临时站点、合成工单及随机文件名，生成的 JSON 可供前后对照。

   ```sh
   python tests/integration/check_case_tools.py \
     --old-checkout "$BASELINE_CHECKOUT" --connector "$ADX_CONNECTOR_JSON" \
     --environment "$ADX_SANDBOX_ID" --browser
   ```

3. 检查输出中两位旧员工的版本指纹、每一阶段模型实际收到的工具名、两份经验引用、真实退出码、复验人、附件哈希和浏览器下载结果。模型决策在这个回归中由可控端点提供，以便精确复测权限。商业模型的独立对照记录在同目录的验收 JSON。
4. 重启恢复测试使用 `tests/integration/check_site_recovery.py`。测试需传入本次和上次的容器镜像，在隔离 Docker 环境中验证重复投递、进程强制终止、冷备份和回滚。

[试点阻塞修复与四案实测](pilot-acceptance.md)
