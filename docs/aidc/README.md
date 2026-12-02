# AIDC Swarm 运维工作台

从相同上游源码树 453dce3054babf7f3a7000c8e57e068de01d8d2e 导入 WorkSwarm 0.2.9。Agent Core 使用锁定的 Python 包 openjiuwen 0.1.21。现有宿主模块保留 jiuwenswarm 导入路径，产品组合在 server/aidc，前端在 channels/web/frontend/src/features/aidc。

## 本机运行

在仓库根目录准备一个独立目录保存模型、员工、身份和工单。首次初始化后请保留这个目录。以下入口默认只监听回环地址。

```sh
uv sync --frozen --python 3.11
(cd jiuwenswarm/channels/web/frontend && npm ci && npm run build:aidc)
export JIUWENSWARM_DATA_DIR="$HOME/.local/share/aidc-swarm"
export AIDC_IDENTITIES_FILE="$JIUWENSWARM_DATA_DIR/identities.json"
python3 deploy/aidc/bootstrap.py "$JIUWENSWARM_DATA_DIR"
export AIDC_MODEL_HOSTS="your-model-host"
umask 077
.venv/bin/uvicorn jiuwenswarm.server.aidc.app:create_app --factory --host 127.0.0.1 --port 18853 --no-access-log
```

打开 http://127.0.0.1:18853 。在本机身份文件找到 admin 的 token 输入登录框。在「模型与凭据」填写实际使用的兼容端点、模型和密钥，测试一轮真实工具调用后设为默认。新建员工时会冻结当时的模型。也可由部署注入 AIDC_MODEL、AIDC_MODEL_URL、AIDC_MODEL_KEY 作为初始默认配置。外部网关、TLS、身份生命周期和备份需要在目标环境单独配置；请限制实例数据目录的读取权限。站点模型配置使用独立密钥加密；WorkSwarm 持有运行所需的已发布模型快照，整个数据卷须作为敏感数据保护。

进入「Agent 团队」，启用 HyperAgent，再创建专长不同的员工。在「运维任务」描述现象、对象和希望得到的证据。总控决定调用 delegate_task 的对象，员工用 read_case_input 读取这张工单的原始材料。调用外部监控需要另行接入。展开原始执行轨迹可核对工具、上游请求、执行和员工版本。在右侧追问同一案，报告从已持久化的事件生成。

告警入口为 POST /api/alerts，使用 alert 身份的 Bearer token，请求体包含稳定的来源消息 key 和 text。重复消息复用原工单。使用同一 API 前缀的 /cases、/cases/{id}/messages、/cases/{id}/executions、/cases/{id}/report 分别用于提交、追问、查看原生事件和下载。页面请求按站点和案件权限检查。新站点身份文件可热更新。模型与员工的修改均需要管理员身份。

## 已验证的第一条运行链

版本记录和去除凭据的运行标识在 g0-run.json。输入是一份合成的存储慢读工单。两个员工分别读取了同一份工单的原始材料，证据来源是人工输入。此记录用于验证真实模型决策、宿主派工、两个独立执行和回投总控。外部监控取证、生产动作、故障恢复、微信真机及试点放行各自需要独立验收。

在独立验收站点设置 AIDC_E2E_URL 与 AIDC_E2E_ADMIN_TOKEN 后，运行 `uv run pytest tests/integration_tests/aidc/test_live_dispatch.py`。它会创建真实员工和真实案件，并对照两份原生工具执行记录及总控的后续轮次。日常回归运行 `uv run pytest --asyncio-mode=auto tests/unit_tests/server/aidc tests/integration_tests/jiuwenmate/test_web_real_core.py`。

## 现场连接与处置

在 AIDC_CONNECTORS_FILE 指定运维方维护的 JSON 文件。根键是租户，其下按服务名配置 transport（stdio、sse、streamable-http）和对应的 command/args 或 url。HTTP 认证头可用 header_env 从运行环境注入。每个 reads 条目声明 id、method、arguments、employees、cases 和 scope。员工看见与自己和当前工单匹配的选项，服务端在每次实际读取时再次检查。站点发现接口是 POST /api/connectors/{服务名}/discover。现场写动作由 actions 单独发布，每项列出 id、description、method、arguments、scope 和 cases。只有切换到此案现场 Edit 的授权管理员才能批准这次提案。外部执行结果未知时不自动重复提交。

[g2-run.json](g2-run.json) 是双节点 ADX 实验的脱敏运行记录。测试客户端在 cloud2 自建沙箱内先取得一条 vLLM 生成响应，再按进程身份定向停止该服务。健康探测失败后通过告警接口建案。总控所选员工使用真实 ADX MCP 查询现场。测试身份通过提案、现场 Edit 与批准接口恢复服务，重复提交同一批准只执行一次。首轮独立复验把资源名填进工具选项并等待确认；补充说明后，验证员工沿原网关获得一条不同 ID 的 HTTP 200 生成响应。整份日志已取回并核对 SHA-256。这条链使用专用测试探针和审批客户端，生产告警系统和真实人员审批仍需在试点核验。

## 复用经验并核对原始执行

在「Skill 与知识」发布方法、现场记忆与来源，再为员工选择可用版本。AIDC 将 Skill 写为含元数据的 SKILL.md，将记忆写为有来源的 Markdown；WorkSwarm 的 InstalledResourceCatalog、员工发布机制和 Agent Core 运行时负责装配与读取。新工单的实际调用见 [g4-run.json](g4-run.json)。在该例中，验证员工先读取当轮工单，通过 skill_tool 选择网关验证方法，再用 read_file 查阅上一轮的记忆。显示的顺序来自宿主事件。

现场批准权限由身份的 grants 数组中的 approve 明确授予，并同时检查案件编辑权和当前现场模式。告警可由管理员认领；案件所有者可分享访问权或交班。运维方应为各身份使用独立 token。

在现有实验 Lima VM 可以用 deploy/aidc/compose.yaml。先编译前端，将 server/aidc/assets 的内容放到 deploy/aidc/ui 作为镜像输入。在 VM 内准备权限为 0600 的 deploy/aidc/site.env，可只包含 AIDC_MODEL_HOSTS，再从界面配置模型。Compose 使用有固定依赖的 workswarm-lima:0.2.9 基础镜像，限制处理机的宿主端口到回环地址，产品使用独立命名卷。首次启动前运行同一镜像中的 python /opt/aidc/bootstrap.py /data 创建身份文件，然后用 docker compose up -d 启动。模型、密钥与实例状态留在该命名卷。

## 微信网关

站点部署启用个人微信、企业微信时，在身份文件中分别为网关配置 role=wechat 或 role=wecom 的独立 token。在站点设置中将平台提供的外部用户 ID 绑定到已有成员。只接私聊，消息格式为案件号、空格、问题。案件编辑权和绑定都在入站时重新检查。接入器通过真实的 openjiuwen-agent-gateway 适配器按原会话回送办理摘要；适配器的 send 返回仅记为 submitted_unverified。外部平台或测试设备的送达证明需要另外留证。单条外部消息只投递一次到总控，出站状态不确定时禁止自动重发。

为独立网关进程注入 AIDC_SITE_URL、AIDC_CHANNEL、AIDC_GATEWAY_TOKEN。个人微信设置 AIDC_WECHAT_CREDENTIAL_FILE 为该实例的私有文件；企业微信设置 AIDC_WECOM_BOT_ID 与 AIDC_WECOM_SECRET。由获授权的操作人执行 python -m jiuwenswarm.server.aidc.gateway，按官方适配器的设备授权流程登录。当前验收覆盖两套适配器的 import、身份映射、同案受理、去重、撤权与出站状态；尚无授权设备的真实收发回执。

专用实例可以在停止服务后使用 deploy/aidc/snapshot.py backup 数据目录 新备份目录，restore 备份目录 新数据目录。工具会验证文件清单、文件哈希和 SQLite 完整性；不覆盖已有数据。备份包含模型、凭据和员工私有数据，需要与在线卷相同的访问保护和加密存储。站点 RPO/RTO 由实际数据规模和运维基础设施测量。

在模型凭据轮换后，先添加新连接，测试并启用，再在同页选择员工发布新模型版本。案件受理时固定总控与员工版本，已有案件保留当时的执行配置。轮换旧凭据后，请通过新工单验证新版本。

工单中可展开「现场证据」核对工具、对象、原始回执，并从该条证据向总控追问。「查看工单报告」在本页展示持久化记录，「下载工单报告」保留同一份内容。若站点希望系统判定恢复，须在事前的动作绑定上声明 verification，包括 server、binding、employees 及 checks。每个检查使用 path 读取回执字段，equals 或 nonempty 判断结果。只有动作执行后、同案同对象、独立员工的新回执满足全部条件时才能结案。g2-run.json 中的历史工单早于此配置，当时的复验可从真实业务响应核对。

Prometheus Alertmanager 的 webhook_configs 可以直接发送标准 v4 通知到 /api/alerts/alertmanager，使用 http_config.authorization.credentials_file 指向专用 alert 身份的凭据。每条告警按来源身份、指纹和触发时间归入案件。重复通知按内容去重，告警恢复另行通知总控核查业务。仅收到 resolved 时不会将案件结案。

工单展开「值班与交接」可认领告警、向指定成员交班，或由负责人接管现场。接管成功会撤销该案所有现场 Edit 并拦住尚未下发的指令；已经下发的动作继续查回执。恢复审批处置后，值班人须重新打开 Edit。

在 Lima 使用隔离的 Docker 网络实测 Prometheus 3.4.1 规则触发、Alertmanager 0.28.1 通知与同案恢复消息；运行标识见 [alertmanager-run.json](alertmanager-run.json)。复演可在已构建产品镜像的 Linux Docker 主机运行 python3 tests/integration_tests/aidc/check_alertmanager.py。该检查采用可控的 Prometheus 表达式，结束时清理测试容器、卷与专用网络。它单独验证监控消息传输，云端 vLLM 演练的告警由专用测试探针发送。

### 现场返回“结果未知”时如何接班

在现场切到 Edit 的人须具备本案编辑权和批准资格。Edit 只在当前工单窗口生效，有效期 15 分钟。API 客户端从 PUT /api/cases/{id}/scene?enabled=true 的响应取得 session；批准和切回 View 时携带 X-AIDC-Scene。升级前已打开的 Edit 需重新开启。人工接管使本案全部窗口回到 View。若确认指令在下发前被拦截，重新生成提案会得到新编号，旧批准无法激活新提案。

写工具正常返回后，适配器仍须按照站点发布的 acknowledgement 条件核对执行回执。未配置条件、工具报错、连接中断或条件不符，均进入“结果未知”。值班人可在现场点击「按原动作编号核查现场」。该入口只调用站点登记的只读查询，逐项比对当初的动作编号、资源和完成条件。缺少外部操作记录时保留待核查；查到实际执行后仍须独立员工复验业务才能结案。老提案保留原有时间线。

例如，现场工具通过 MCP 文本返回 JSON，写动作接受 operation 参数，现场有按 operation 查执行记录的接口，可在动作绑定增加以下字段。journal 须是同一 MCP 服务已经发布的只读绑定，具有同案和相同 scope。

```json
{
  "action_id_argument": "operation",
  "acknowledgement": [{"path":["content",0,"text","$json","state"],"equals":"executed"}],
  "reconciliation": {
    "read_binding":"journal", "id_argument":"operation",
    "id_path":["content",0,"text","$json","operation"],
    "scope_path":["content",0,"text","$json","target"],
    "checks":[{"path":["content",0,"text","$json","state"],"equals":"executed"}]
  }
}
```

The site action journal is optional. Without a matching acknowledgement, execution remains unknown. Reconciliation queries the original command ID and target through an authorized read binding. It never resends the write. Business recovery requires a separate verification receipt.
