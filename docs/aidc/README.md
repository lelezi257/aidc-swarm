# AIDC Swarm 运维工作台

当前发行包是 aidc-swarm，员工宿主从 WorkSwarm 引入，运维能力由 aidc_swarm 组合。进入「设置」可以切换模型、渠道和站点。本文中的既有演练数据有其各自的版本和环境。

案件工具的授权方式、真实模型收到的清单和可重跑的升级验收见[案件工具权限与验收](case-tool-permissions.md)。
自带 Skill 和知识的导入、发布、分配及工单中的读取验证见[站点资产库](experience-library.md)。

## 本机运行

在仓库根目录准备一个独立目录保存模型、员工、身份和工单。首次初始化后请保留这个目录。以下入口默认只监听回环地址。

```sh
(cd web && npm ci && npm run build)
uv sync --frozen --extra test --python 3.11
export AIDC_DATA_DIR="$HOME/.local/share/aidc-swarm"
uv run aidc-swarm init
uv run aidc-swarm serve --port 18853
```

打开 http://127.0.0.1:18853 。在本机身份文件找到 admin 的 token 输入登录框。在「模型与凭据」填写实际使用的兼容端点、模型和密钥，测试一轮真实工具调用后设为默认。新建员工时会冻结当时的模型。也可由部署注入 AIDC_MODEL、AIDC_MODEL_URL、AIDC_MODEL_KEY 作为初始默认配置。外部网关、TLS、身份生命周期和备份需要在目标环境单独配置；请限制实例数据目录的读取权限。站点模型配置使用独立密钥加密；WorkSwarm 持有运行所需的已发布模型快照，整个数据卷须作为敏感数据保护。

进入「Agent 团队」，启用 HyperAgent，再创建专长不同的员工。在「运维任务」描述现象、对象和希望得到的证据。总控决定调用 delegate_task 的对象，员工用 read_case_input 读取这张工单的原始材料。调用外部监控需要另行接入。展开原始执行轨迹可核对工具、上游请求、执行和员工版本。在右侧追问同一案，报告从已持久化的事件生成。

告警入口为 POST /api/alerts，使用 alert 身份的 Bearer token，请求体包含稳定的来源消息 key 和 text。重复消息复用原工单。使用同一 API 前缀的 /cases、/cases/{id}/messages、/cases/{id}/executions、/cases/{id}/report 分别用于提交、追问、查看原生事件和下载。页面请求按站点和案件权限检查。新站点身份文件可热更新。模型与员工的修改均需要管理员身份。

## 员工宿主与派工

[工单派工决策](dispatch-architecture.md)说明产品队列与 WorkSwarm 员工宿主的职责。[宿主回归验收](host-regression.md)列出测试覆盖、升级实测和复演入口。

## 已验证的第一条运行链

版本记录和去除凭据的运行标识在 g0-run.json。输入是一份合成的存储慢读工单。两个员工分别读取了同一份工单的原始材料，证据来源是人工输入。此记录用于验证真实模型决策、宿主派工、两个独立执行和回投总控。外部监控取证、生产动作、故障恢复、微信真机及试点放行各自需要独立验收。

在独立验收站点设置 AIDC_E2E_URL 与 AIDC_E2E_ADMIN_TOKEN 后，运行 `uv run pytest tests/integration/test_live_dispatch.py`。它会创建真实员工和真实案件，并对照两份原生工具执行记录及总控的后续轮次。日常回归先构建 Web，再运行 `uv run --extra test pytest`，其中包含[迁入的上游员工宿主回归](host-upstream-tests.md)。

## 现场连接与处置

在 AIDC_CONNECTORS_FILE 指定运维方维护的 JSON 文件。根键是租户，其下按服务名配置 transport（stdio、sse、streamable-http）和对应的 command/args 或 url。HTTP 认证头可用 header_env 从运行环境注入。每个 reads 条目声明 id、method、arguments、employees、cases 和 scope。员工看见与自己和当前工单匹配的选项，服务端在每次实际读取时再次检查。站点发现接口是 POST /api/connectors/{服务名}/discover。现场写动作由 actions 单独发布，每项列出 id、description、method、arguments、scope 和 cases。只有切换到此案现场 Edit 的授权管理员才能批准这次提案。外部执行结果未知时不自动重复提交。

[g2-run.json](g2-run.json) 是双节点 ADX 实验的脱敏运行记录。测试客户端在 cloud2 自建沙箱内先取得一条 vLLM 生成响应，再按进程身份定向停止该服务。健康探测失败后通过告警接口建案。总控所选员工使用真实 ADX MCP 查询现场。测试身份通过提案、现场 Edit 与批准接口恢复服务，重复提交同一批准只执行一次。首轮独立复验把资源名填进工具选项并等待确认；补充说明后，验证员工沿原网关获得一条不同 ID 的 HTTP 200 生成响应。整份日志已取回并核对 SHA-256。这条链使用专用测试探针和审批客户端，生产告警系统和真实人员审批仍需在试点核验。

## 复用经验并核对原始执行

在「Skill 与知识」发布方法、现场记忆与来源，再为员工选择可用版本。AIDC 将 Skill 写为含元数据的 SKILL.md，将记忆写为有来源的 Markdown；WorkSwarm 的 InstalledResourceCatalog、员工发布机制和 Agent Core 运行时负责装配与读取。新工单的实际调用见 [g4-run.json](g4-run.json)。在该例中，验证员工先读取当轮工单，通过 skill_tool 选择网关验证方法，再用 read_file 查阅上一轮的记忆。显示的顺序来自宿主事件。

现场批准权限由身份的 grants 数组中的 approve 明确授予，并同时检查案件编辑权和当前现场模式。告警可由管理员认领；案件所有者可分享访问权或交班。运维方应为各身份使用独立 token。

在现有实验 Lima VM 可以用 deploy/aidc/compose.yaml。先编译前端，将 server/aidc/assets 的内容放到 deploy/aidc/ui 作为镜像输入。在 VM 内准备权限为 0600 的 deploy/aidc/site.env，供 Compose 读取部署环境变量，再由站点管理员从界面配置模型。Compose 使用有固定依赖的 workswarm-lima:0.2.9 基础镜像，限制处理机的宿主端口到回环地址，产品使用独立命名卷。首次启动前运行同一镜像中的 python /opt/aidc/bootstrap.py /data 创建身份文件，然后用 docker compose up -d 启动。模型、密钥与实例状态留在该命名卷。

## 微信网关

1. 在站点身份文件为个人微信或企业微信网关配置独立的 wechat 或 wecom 身份。在 Web 打开「站点接入 → 消息渠道」，将外部账号绑定到站点成员。默认只发送办理通知。勾选「在该私聊回送本案总控的共享答复」后，该账号还会收到总控最后一次共享答复的前 1200 个字符。
2. 在独立网关进程设置 AIDC_SITE_URL、AIDC_CHANNEL、AIDC_GATEWAY_TOKEN。个人微信指定 AIDC_WECHAT_CREDENTIAL_FILE，企业微信提供 AIDC_WECOM_BOT_ID 和 AIDC_WECOM_SECRET。运行 `aidc-swarm gateway`，由设备持有人按原生适配器的登录流程授权。AIDC_GATEWAY_STATE_DIR 可指向持久卷；默认目录为 ~/.local/share/aidc-swarm/gateways，按站点地址和渠道分别保存私有配置。渠道页面显示最近一次网关心跳和适配器就绪状态。
3. 在已绑定的私聊发送「案号 问题」。拥有该案编辑权的成员可以继续原会话。站点保存待回信记录，加密保存原会话路由。网关可在员工办理期间退出。恢复后，它等待本轮委派和总控回报全部结束，重新核对成员和权限，再领取回信。解除绑定会取消尚未领取的回信。领取后若发送结果未知，值班人从 Web 核查。
4. 打开原工单，右侧 HyperAgent 会话和执行时间线都显示办理状态。看到「适配器已返回，收件人尚未确认」时，站点只知道平台调用已经返回。由原账号在原私聊复制回复末尾的确认指令，Web 才显示「原私聊收件人已确认收到」。确认消息不会再次触发员工办理。

[渠道重启实测记录](channel-recovery-run.json)包含一次真实 WorkSwarm 委派、员工取证、回投和唯一出站请求。可运行 `python tests/integration/check_channel_recovery.py` 复演。三个进程分别收信、回信和确认，个人微信适配器使用本机 iLink 测试端点；企业微信的集成测试核到原生适配器调用 SDK 的收件人参数。两项使用测试身份，正式送达待授权设备验证。

专用实例可以在停止服务后使用 deploy/aidc/snapshot.py backup 数据目录 新备份目录，restore 备份目录 新数据目录。工具会验证文件清单、文件哈希和 SQLite 完整性；不覆盖已有数据。备份包含模型、凭据和员工私有数据，需要与在线卷相同的访问保护和加密存储。站点 RPO/RTO 由实际数据规模和运维基础设施测量。

在模型凭据轮换后，先添加新连接，测试并启用，再在同页选择员工发布新模型版本。案件受理时固定总控与员工版本，已有案件保留当时的执行配置。轮换旧凭据后，请通过新工单验证新版本。

工单中可展开「现场证据」核对工具、对象、原始回执，并从该条证据向总控追问。「查看工单报告」在本页展示持久化记录，「下载工单报告」保留同一份内容。若站点希望系统判定恢复，须在事前的动作绑定上声明 verification，包括 server、binding、employees 及 checks。每个检查使用 path 读取回执字段，equals 或 nonempty 判断结果。只有动作执行后、同案同对象、独立员工的新回执满足全部条件时才能结案。g2-run.json 中的历史工单早于此配置，当时的复验可从真实业务响应核对。

Prometheus Alertmanager 的 webhook_configs 可以直接发送标准 v4 通知到 /api/alerts/alertmanager，使用 http_config.authorization.credentials_file 指向专用 alert 身份的凭据。每条告警按来源身份、指纹和触发时间归入案件。重复通知按内容去重，告警恢复另行通知总控核查业务。仅收到 resolved 时不会将案件结案。

工单展开「值班与交接」可认领告警、向指定成员交班，或由负责人接管现场。接管成功会撤销该案所有现场 Edit 并拦住尚未下发的指令；已经下发的动作继续查回执。恢复审批处置后，值班人须重新打开 Edit。

在 Lima 使用隔离的 Docker 网络实测 Prometheus 3.4.1 规则触发、Alertmanager 0.28.1 通知与同案恢复消息；运行标识见 [alertmanager-run.json](alertmanager-run.json)。复演可在已构建产品镜像的 Linux Docker 主机运行 python3 tests/integration/check_alertmanager.py。该检查采用可控的 Prometheus 表达式，结束时清理测试容器、卷与专用网络。它单独验证监控消息传输，云端 vLLM 演练的告警由专用测试探针发送。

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

### 新告警怎样获得现场工具

站点管理员可以在 MCP 的 reads 或 actions 条目中登记 alert_match。比如某存储对象的绑定如下，query_prometheus 的查询参数由管理员预先设定。

```json
{
  "id": "volume-read-alert",
  "method": "query_prometheus",
  "arguments": {
    "datasourceUid": "aidc-metrics",
    "queryType": "instant",
    "endTime": "now",
    "expr": "ALERTS{alertname=\"VolumeReadSlow\",site=\"east-wing\",resource=\"vol-a\",alertstate=\"firing\"}"
  },
  "scope": "east-wing/vol-a",
  "employees": ["填入已发布员工的 ID"],
  "alert_match": {
    "source": "monitor-a",
    "labels": {"alertname":"VolumeReadSlow","site":"east-wing","resource":"vol-a"}
  }
}
```

当 monitor-a 身份通过 Alertmanager 接口建案，且标签逐项相等时，系统把当时匹配的操作随工单一起保存。值班人可在「现场证据 → 受理时匹配的现场范围」核对来源和操作。只有本案获准的员工能执行已匹配的读操作。生产写动作另走现场 Edit 和逐动作审批。更换查询参数、目标地址或删掉规则后，老工单中的这条自动匹配立即失效。告警重复投递会复用原来的工单和匹配记录。人工输入相同的标签文字不会触发自动授权。已有 cases 显式授权仍可使用。

An authenticated Alertmanager source and an exact label match select fixed site bindings when a case is first accepted. Tool arguments come from the published site configuration. A repeated notification cannot broaden the incident's access. An explicit case assignment remains available for manually opened investigations.

管理员也可以打开「站点接入 → 告警与现场工具」，选择已发布的操作、告警身份和必须全部命中的标签。保存后新告警按新规则匹配。可以关闭自动匹配，或恢复运维方部署的原规则。界面只修改告警关联；连接器地址、凭据引用、方法和参数沿用运维方的部署配置。服务器记录修改者、时间和变更，拒绝覆盖其他管理员已经保存的新版本。

### 在独立 Docker 项目复演指标与日志取证

在已有产品镜像的实验 VM 上运行以下命令。脚本会拉起临时实例、生成本次日志标记，在同一张工单上核对触发、取证和告警消退，最后清理本次容器、卷与网络。带 --evidence-dir 时，会在指定目录按新工单号保存原始 Markdown 报告、宿主轨迹和验收摘要。

```sh
python3 tests/integration/check_alertmanager.py --observability --evidence-dir ./aidc-acceptance
```

这个用例运行真实的 Grafana、Grafana MCP、Prometheus、Loki、Alertmanager 和员工宿主。为稳定地复测数据路径，实验模型固定选择一次派工和两次读工具。判定依据为指定对象的 Prometheus 数值、Loki 中本轮唯一的日志行、另一对象日志的排除、两条 MCP 回执和宿主的工具完成事件。原始模型自主派工另外见 g0-run.json。Grafana 与 MCP 使用站点独立身份的方式及部署参数参见[官方 MCP 项目](https://github.com/grafana/mcp-grafana)。

[本次跨系统验收摘要](observability-run.json) 包含实际数值、工单号、员工号和两份回执的 SHA-256，可与导出的原报告逐项对照。产品界面的「原始执行轨迹」按宿主事件时间展示派工、读工具和员工结束，跨员工查看时也沿用同一时间轴。

## 模型不可用时保留告警，恢复后逐批派工

管理员打开「站点接入 → Agent 派工队列」可以查看本站排队和已受理的轮数。暂停新派工后，入口继续接收告警并返回工单号。已经受理的轮次继续办理，子员工产生的新回报可以在队列里等候总控。可先设置并发数再恢复派工。上限计算总控、员工和回报轮次，调低上限时让已受理的轮次自然结束。0 表示不限。队列控制与现场处置权限各自独立。

[Linux 恢复演练的实测记录](recovery-run.json) 包含两次强制终止、同源重投、冷备份恢复和上一版镜像读取历史报告。演练用 4 个发送线程向一台独立实例投递 12 个合成告警，每个投两次，恢复后再各投一次。每案最终分别有一个总控首轮、一次子委派和一次回报总控；原生工具轨迹也逐案核对。模型返回固定选择，以便测量派工和持久化。耗时只描述该实验机和负载。

在有两个已构建镜像的独立 Linux Docker 主机，以有权运行 Docker 并为临时数据设置 UID 的身份执行：

```sh
python3 tests/integration/check_site_recovery.py \
  --image aidc-swarm-console:latest --prior-image aidc-swarm-rollback-test:cad6922
```

脚本自动清理临时容器、内部网络和数据。版本回退的测量使用已完成所有员工轮次的冷备副本，核对历史时间线和报告。回退到不识别派工暂停设置的旧版本前，先用新版本将队列排空。冷备恢复只能回到备份时间点；随后受理的告警需要来源重投，首次重建会取得新案号。生产站点需要按自己的告警量、允许的数据丢失窗口和恢复时间目标另行测量。

Administrators can pause new employee dispatch and set a per-site concurrency limit under Site integration. Intake stays online. Already admitted work continues. The queue and policy survive restarts. The isolated recovery exercise measures two forced restarts and restores a cold snapshot. Image rollback checks historical reads on a drained copy. Source replay is required for alerts first received after the backup.

在工单中打开「HyperAgent 派工」。每张卡对应一次真实委派，列出收到问题的员工、当时的版本和总控是否已受理这份回报。「查看本次员工轨迹」只显示该次宿主请求的事件；同一个员工再次被调用时有自己的卡。「向总控追问」会把该委派的问题放进右侧同案输入框，值班人可修改后发送。

The incident workbench links each assignment to its worker request and to the coordinator turn handling its return. Inspect one turn or ask a follow-up in the same incident.

工单右侧显示当前成员和本案 View 或 Edit。负责人在「值班与交接」按成员 ID 分享、降权或收回这张工单。View 可以读工单，Edit 可以追问；批准现场写入还需身份具有 approve 并进入现场 Edit。使用编辑者身份撤回后，原浏览器会在下次刷新数据时清除该案。若发送成功但浏览器没有收到回执，同一窗口中重试未修改的消息会沿用原消息编号。成员无法从另一个站点访问同案操作。站点管理员可以查看本站未认领告警。

Case owners share or revoke case access from the duty panel. The conversation displays the signed-in member's effective access. Case editing, site administration and approval of changes are separate grants. Retrying an unchanged draft after a lost HTTP response reuses the same message identifier.

### 在工单里验证员工如何使用经验

在「HyperAgent 派工」选择具体员工的「查看本次员工轨迹」。其中的候选 Skill 来自该轮宿主冻结的员工版本，候选 Memory 来自该版本的知识副本目录。点击文档名可核对是否有这次执行的成功读取事件。如果旧站点的副本缺失，界面明确标出。只有原生 skill_tool 的准确技能名，或 read_file 指向该版本已装配的知识文件，才计作对应读取；搜索词和其他目录里的同名文件不计入。

「Skill 与知识」让管理员打开实际发布的 SKILL.md 和 Memory 原文，并与同名经验的早期版本逐行对照。选择员工会预选当前发布版本的全部绑定。修改一项保留其余选择；另一个管理员已经修改过时，提示重新载入。宿主先保存草稿，再发布到员工；发布失败时旧发布版本继续生效，页面标记有未发布配置。

In a worker's turn, compare the resources available to its frozen release with successful native read events. Administrators can inspect the original published documents, compare releases, and edit an employee's current selections with revision checks.

### 在工单中共享指标，单独授权查看原始日志

站点可以在 MCP 的读取绑定、写动作或对账读取上设置 `original_grant`。例如，Loki 绑定指定 `"original_grant":"source:raw-loki"`，并通过 `"summary_fields":{"resource":["content",0,"text","$json","data",0,"labels","resource"]}` 只共享资源名。字段路径由站点配置，`$json` 表示解析该层的 JSON 文本。授权来源只允许公开标量字段。未配置共享字段时只给出回执标识和校验值。已有的普通绑定继续按原契约返回完整结果。

站点收到受限结果时，将原件和共享回执在同一事务中落盘。员工工具结果、共享聊天和报告只得到所选字段；原件下载按当前案件访问权及身份的具体 grant 再次授权。现场验证器仍可在服务端按预先发布的验收条件核对原始业务回执。原件授权对新采集的受限记录生效。部署时需要同时检查历史工单、外部 MCP 日志和备份的保留范围。

[真实 Loki 原件撤权演练](source-grant-run.json) 在独立容器中运行 Prometheus、Alertmanager、Grafana、Loki、Grafana MCP 与 WorkSwarm。只将卷名放入工单，实际日志行保存在原件；授权人下载后核对摘要。撤掉原件 grant 后，同一身份可读报告，原下载地址返回 403。复跑命令为 `python3 tests/integration/check_alertmanager.py --protected-log`。

Protected source operations publish only approved scalar fields to the worker and the shared case. The immutable original requires both current case access and the specific source grant on each download. Enabling a grant applies to newly collected evidence.

值班总览可以按「我负责」「待人工处理」「未结案」「已结案」筛选，并按案号、现象、对象和负责人搜索。待核查现场、待审批和员工等待确认分别来自现场动作状态和员工执行记录。只有已记录独立复验结案的工单才标为已结案。管理员可以在首页「站点配置」看到已发布的总控和员工、当前模型配置以及已登记的连接器和渠道绑定，再进入对应页面设置。

The overview filters visible cases by owner, attention needed and closure, and links operators to the original case. Site setup distinguishes configured services from a tested model connection.

结案时保存报告正文。编辑者仍能在原工单右侧署名追问，总控可读取结案依据及已经共享的验证回执。后续对话显示在时间线上，原报告仍可按当时内容下载。结案后尝试再派员工、读取现场或批准另一项现场操作时，服务端会拒绝；新的现场调查可以另建任务。升级前已结案的工单按当时的事件范围重建历史报告。

A verified closure stores the report in the same transaction. Follow-up questions can refer to the archived evidence while the original report stays available. Closed cases reject further site operations.

交班分两步。负责人填写接班成员和遗留事项，接班人可以从首页「待人工处理」打开同案，确认后才成为负责人。等待期间暂停新派工和新的现场指令，仍可阅读证据。发起人和接班人都能取消；收回被邀请人的本案访问时，旧确认链接也会失效。若本案处于人工接管，交班成功后由新负责人接续。

A handoff requires the named recipient to accept the current offer. Its temporary case access ends on cancellation or revocation. Confirming it preserves the operator history and transfers an existing manual hold.

「Agent 团队」允许管理员修改专项员工名称与职责、发布新版本或停用。开案时总控收到本站已发布且启用的候选员工。旧案的名称、职责和版本保存在受理记录中。需要新能力时，有本案 Edit 的人在「关联调查」填写新的目标，交给总控按当前团队派工。两案分别管理访问权和现场授权。只有同时可读的任务才会出现在关联列表。

Administrators can publish revised specialist roles or remove them from new assignments. Open a related investigation from the original case to use today's published team. Related cases have independent membership and source bindings.

### 同一个模型会不会按经验调整操作

对照实验使用三张全新的工单。前两张问同一句“推理进程重启后，怎样核实恢复”，分别由旧版和新版员工办理。第三张改问磁盘空间，保留相同候选经验。每轮由真实本地模型决定如何委派和调工具。MCP 的进程和业务响应是实验回执，磁盘数值由宿主实际读取。真实推理服务的恢复记录在上面的双节点实验中。

复验时，在本机启动支持工具调用的 OpenAI 兼容模型，分别执行以下三种方案。每次创建临时站点，输出工单编号、原生工具事件、命中文档和取证回执。程序会在有检查未通过时返回非零退出码，末尾 JSON 保留该次结果。比较观察到的工具顺序和回执，不以员工在答复中声称做过的检查作为证据。

```sh
for procedure in self-contained site-specific receipt-checklist; do
  .venv/bin/python tests/integration/check_experience_contrast.py \
    --local-model "$LOCAL_MODEL_NAME" --endpoint "$LOCAL_MODEL_ENDPOINT" \
    --procedure "$procedure" > "$procedure.json"
done
```

The local comparison uses fresh conversations and published employee versions. It checks native Skill/Memory reads, subsequent probes, ordered receipts and an unrelated storage incident. Synthetic serving measurements are labeled in the output.

[九张工单的读取和执行记录](g4-release-comparison.json)来自同一份经 SHA-256 校验的 Qwen3-4B-Instruct 权重。每种写法各跑旧版、候选版、磁盘反例三张工单。三次实验都使用相同角色指令，角色不指定文件名。

| 候选版的写法 | 工单里实际发生了什么 |
|---|---|
| Skill 已经给出完整操作 | 员工取到了两份现场回执，但没有读 Memory。 |
| 站点规则放入 Memory | 员工读了 Skill 和 Memory，取得业务回执，却漏掉进程回执；磁盘反例查到了容量，也没有读取磁盘 Skill。 |
| Skill 要求按顺序核对两个不同的工具回执 | 员工先读 Skill 和 Memory，再先查进程、后查业务。磁盘反例读了磁盘 Skill 并改查容量。 |

每种写法只有一次三工单对照，运行记录可用于拒绝一次漏检的发布，也可以在不同模型上重做。它们没有给出模型的生产稳定率。

## 从空站点到接第一班

登录后在「模型与凭据」添加工具型模型、测试并启用。「Agent 团队」发布总控和至少一名专项员工，「Skill 与知识」绑定员工可用版本。「站点接入 → 首次接入试派」使用正常开案入口；点「任务与派工」展开该员工，逐条核对读取原始委托、回报和下一次总控执行。命名空间须满足 WorkSwarm 的标识符约束，值班人的中文姓名可直接作为站点成员名。

站点运维人员通过 `AIDC_CONNECTORS_FILE` 预配服务，也可用同结构的 `AIDC_PROVIDER_CATALOG_FILE` 提供候选模板。后者须由管理员在「可发布的现场连接」审阅操作、员工及资源范围并发布。发布会查询真实 MCP 工具目录。候选文件变动会使旧发布失效，该版本须重新审阅。同一契约可由不同命名的服务提供。健康检查约每 90 秒重新握手，界面分别显示握手是否过期、哪些操作已发布。模型、MCP 和站点成员文件放在部署账户可读的受保护位置。可选 `AIDC_DOMAINS_FILE` 格式为 `{"站点ID":[{"name":"其他已接业务域","url":"https://站点门户/业务域"}]}`。

动作模板的 `decision` 支持 `basis/prerequisite/benefit/cost/inaction/risk/rollback`。有候选但没有执行器时，配置 `unavailable_reason`，页面展示缺少的能力，服务端也会拒绝提案。为独立复验设置单独的员工及读绑定，例如 `"after_action":{"server":"cooling","binding":"spare-pump"}`。生产批准、MCP 执行、独立业务复验分别留痕。来源可以通过 `scene_fields` 显式映射 site、object、signal、value、sampled_at 等共享字段；`observation_check` 可校验 site、object 和 max_age_seconds。不匹配的值保留缺口，不能据此结案。

## 从聊天处理值班决策

在工单右侧沿时间顺序查看提案、审批、执行回执、交接与独立复验。点击「查看记录」可打开本案对应的原始事件；待审批提案还可点「处理方案」。审批人可以填写理由退回，总控在本案接到一条补查消息。提案从登记起有效 15 分钟，过期或退回后必须填写新核实的现场情况、生成新提案并重新批准。结果未知时继续按原动作编号核查。升级前的待批提案沿用原登记时间。

## 排班与消息渠道

在「站点接入 → 值班与通知」发布时段、等级、主班、备班和认领期限。指定等级优先于通配班次。停止班次只影响以后收到的新告警。无匹配班次时，按「无人排班时通知」选择的负责人和备班发出通知。未配置时，按成员 ID 排序选本站可用管理员兜底；只有一位管理员时没有第二接收人。设置页显示实际接收人，建议启用值班前指定两人和超时。未配置外部渠道时通知进入站内收件箱。新告警和通知共用一个事务，认领或关闭会停止尚未触发的升级。主班、备班要有本站协作资格；值班权限不包含生产动作批准。

通知先写入个人值班收件箱。若设置 `AIDC_NOTIFICATION_ROUTES_FILE`，格式为 `{"站点ID":{"成员ID":"https://站点通知接收器/路径"}}`，将案号、通知阶段和唯一通知号发送给该接收器。无独立通知路由时，若值班人与唯一企业微信账号绑定，在线企业微信网关会领取通知并主动私发；没有唯一映射时保留站内通知。平台受理、结果不明和本人认领分别记录，结果不明要核查原编号。

「站点接入 → 消息渠道 → 连接微信和企业微信」可显示来自个人微信网关的实时扫码质询，并以加密方式配置企业微信机器人。站点仍须部署对应网关进程，并提供该站点的网关角色身份。企业微信网关设置 `AIDC_MANAGED_CHANNEL_CONFIG=1` 时采用 Web 保存的机器人凭据，轮换后重新建立连接；已有以环境变量配置的网关继续按原方式运行。扫码内容只在管理员可见的短时内存中，设备登录凭据留在网关。私聊带案号时按授权归案；不带案号且只有一张可编辑的未结案时可归入，多个候选时须重新指定。凭据、扫码质询和收件人的实际身份不应进入共享工单或截图。

[首版设计对照和现场验收清单](review/README.md) · [交互画面对照](review/index.html)


### 有任务运行时升级

计划升级前，管理员在派工设置暂停接收新任务进入执行，待在途数量归零后再换镜像，启动后恢复原派工策略。期间收到的告警和员工回报保存在队列。进程收到 SIGTERM 后会继续等待已经开始执行的员工，默认等待 60 秒，可用 AIDC_DRAIN_SECONDS 调整。Compose 留出 90 秒停机时间，调整等待时应同步调整容器期限。超过期限或遭到强杀时，值班人应核对工单里的员工终态及外部动作回执，再继续调查。回执未知的写操作应按原编号核查。

[从空白站点接入 Kubernetes 实验现场](customer-site.md)记录首次接入、告警触发、授权动作和独立推理复验的操作路径。

[工单派工架构决定](dispatch-architecture.md)记录 AIDC 工单队列和 WorkSwarm 员工宿主的职责。
