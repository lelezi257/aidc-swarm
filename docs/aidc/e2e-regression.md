# AIDC Swarm 一键端到端回归

在测试工作区的仓库根目录运行。默认启动 13 个用例。加上 `--with-continuity` 同时运行 3 个续办与接管用例。每次运行都生成新的证据目录。任何已选用例或现场清理失败，命令返回非零。

```sh
./scripts/test-e2e.sh \
  --model-profile .local/e2e-model.json \
  --adx-profile .local/e2e-adx.json \
  --with-continuity
```

## 环境

- 本机需要 `uv` 和 Node.js 20 或更新版本。入口会补装仓内锁定的 Web 依赖并构建 UI，默认准备 Playwright Chromium。已有 Chrome 或 Chromium 可通过 `--chromium` 指定二进制。已有项目虚拟环境可通过 `AIDC_E2E_PYTHON` 指定 Python。
- Kubernetes 与 Slurm 用例使用专用 Lima K3s 测试机和当前 Docker 环境。默认 Lima 名称为 `aidc-customer-k8s`，可用 `--kube-vm` 改。K3s 测试节点需要预放 `/opt/aidc-customer-model/smollm2.gguf`。每轮创建唯一命名的命名空间和 Slurm 容器，记录所有权并在结束后核对清理。
- ADX 指向现有专用测试集群的 HTTPS loopback 入口。每轮签发短期专用租户密钥，创建真实沙箱。用例结束后确认沙箱不再出现在目录里，并撤销该密钥。原有沙箱和租户凭据由原站继续使用。
- 真实模型需要可调用工具的兼容接口。用例每轮发出同一条恢复验收指令，真实模型决定读取哪些经验和调用哪个已授权的只读工具。MCP 回执来自测试探针。

私有配置放在本地忽略目录，使用已有测试环境的参数。模型密钥和 ADX 管理员密钥不会写入结果文件。

`.local/e2e-model.json` 的字段

| 字段 | 内容 |
| --- | --- |
| `model` | 测试模型 ID |
| `endpoint` | 兼容 OpenAI 工具调用的接口，例如本机代理的 `http://127.0.0.1:PORT/v1` |
| `key` | 该测试模型的 API Key |

`.local/e2e-adx.json` 的字段

| 字段 | 内容 |
| --- | --- |
| `address` | 现有测试集群的 loopback `主机:端口` |
| `ca_file` | TLS CA 文件的绝对路径 |
| `admin_key_file` | 测试集群管理员密钥文件的绝对路径 |
| `image` | 测试集群已经可用的镜像引用，宜固定摘要 |
| `runtime` | 可选，默认 `runsc` |
| `sdk_path` | SDK 已安装时可省略，也可填包含 `adx_environment` 的目录绝对路径 |

## 用例和验收条件

| 用例 | 判定依据 |
| --- | --- |
| `lost_receipt` | 动作已执行时断开 MCP。普通值班员在 Web 核查原编号，等独立复验，签收并打开报告。现场只写一次。 |
| `refused`、`cross_case` | 区分查无记录、对象不符和确实未执行。允许重新提案。拦截另一张工单对未核查对象的重复动作。 |
| `stale`、`expiry`、`handoff` | 最新复验失败拦住结案，过期提案不可执行，接班人被降权或超时时退回原负责人。 |
| `restart`、`outage` | 调查时杀进程、模型返回 503，验证案件继续或安全重派。重复要求重派只形成一次任务。 |
| `empty-station` | 在网页从空站启用模型、HyperAgent、员工、资产、告警入口、排班和 Kubernetes 只读连接。重复提交无重复项，工作台显示真实测试 Deployment 的就绪副本数。 |
| `k8s-inference` | 从网页应用观察模式，Alertmanager 复投保持一条观察记录。值班员转单后，HyperAgent 派工。调查员请求确认停机计划。站点重启后待办仍在，值班员在原委派补线索，复验从原入口得到新的 HTTP 200 和生成文本。 |
| `slurm-resume` | 在同站从网页开启匹配规则的自动接单。Slurm 作业停滞触发一张工单，经过人工审批和交班。重启站点后按原动作编号核查，现场只重排一次，从故障前检查点续跑且步数增加。 |
| `adx-only` | 另开空站，先配置一个不可达的 ADX 地址，再成功接入真实沙箱。工作台只显示 ADX 的资源及工具。单项禁用和重新启用后，资源卡随接入状态变化。 |
| `experience-impact` | 同一句恢复请求下，旧 Skill 只查进程。保留同一份知识、只换 Skill，增加业务探测。再只换知识版本，第二次探测从 `route-a` 切到 `route-b`。核对原生读取顺序和两个不同的事务回执。存储对照只调用容量工具，其他资料读取另留在观察记录里。 |

查看清单和重跑具体场景

```sh
./scripts/test-e2e.sh --list
./scripts/test-e2e.sh --faults-only
./scripts/test-e2e.sh --case lost_receipt --case stale
./scripts/test-e2e.sh --case experience-impact --model-profile .local/e2e-model.json
```

Kubernetes 与 Slurm 主流程共享一个浏览器工作台。选择其中任意一个都会跑两条，结果分别列在汇总中。现场调用真实工作负载，模型判断由测试夹具固定，便于重复验证审批与重启。只选择八个异常中的用例时，站点和 MCP 都在本机回环运行。

可选用例 `--case real-workloads --model-profile .local/e2e-model.json` 使用一套新建并独立清理的 K8s 命名空间和 Slurm 容器。真实模型通过 HyperAgent 派工、申请固定的恢复动作并复验。测试操作员按现有接口认领、授权并签收，结果和工具轨迹在 `real-workloads/real-replay.json`。可与各个 `--case` 一起运行，或用 `--with-real-workloads` 将它加到默认 13 项。

## 跨渠道续办、后台命令与人工接管

| 用例 | 在哪里操作 | 通过时能看到什么 |
| --- | --- | --- |
| `gitea-continuity` | 打开任一工单的「调查 → 外部工单续办」，选择工单连接、Issue 编号和原委派。在派工卡点「补充线索给本任务」，再从 Gitea Issue 评论。 | 右侧时序连续显示 Web 和 Gitea 线索。回报下的「查看本次调查依据」打开该轮员工轨迹。测试实际启动本地 Gitea 容器，签名 Webhook 重送、重启、无权限评论、相似标题及显式编号各有独立断言。 |
| `adx-live-followup` | 员工在获授权的 ADX 沙箱提案，审批人从「处置与复验」批准。显示「查看后台命令」后，从原派工卡继续补充线索。 | 同一员工的受理和回报位于「后台命令已启动」之后、退出回执之前。重启后的 ADX 实时查询仍返回 `RUNNING`，终态返回原员工。沙箱记录只启动了一次。 |
| `slurm-takeover` | 在「处置与复验」改调查目标并重新提案。批准后从顶部「人工接管 → 人工接管现场」接手。换班后用「按原动作编号核查现场」。 | 旧提案不能批准。接管先于回执丢失，接班人仍能对账。现场只收到一次重排，按原作业、原检查点继续运行。恢复审批处置后，独立员工复验并出具报告。 |

这三条用例让测试模型固定派工选择，真实运行 Gitea、ADX 和 Slurm。加跑 `experience-impact` 会另外验证真实模型选择经验后调用的实际工具。Gitea 默认使用容器镜像 `ghcr.io/go-gitea/gitea:28.4.0-rootless`。桥接配置见 [Gitea 工单桥接](../../examples/gitea-ticket-bridge/README.md)。

ADX 后台命令沿用沙箱动作审批。在站点已有的 ADX 动作绑定里，给 `command_run` 的 `arguments` 增加 `"background_receipt": true`。绑定须固定 `environment_id`，并以 `action_id_argument: "command_id"` 注入已审批动作编号。Swarm 通过独立的 `command_status` 查原 ID。若结果一直无法核实，工作台提示按原编号对账。员工收到补充线索时仍使用本案有权读取的工具。

```sh
./scripts/test-e2e.sh --case gitea-continuity
./scripts/test-e2e.sh --case adx-live-followup --adx-profile .local/e2e-adx.json
./scripts/test-e2e.sh --case slurm-takeover
```

## 失败时先看什么

1. 运行开始时终端显示 `Evidence:` 目录。先打开根目录的 `summary.json`，找到失败用例的 `detail` 和 `evidence`。用 `--output` 指定新的目录也可以。
2. 看用例的 `scenario.log` 或 `browser.log`。浏览器断言会写出未满足的条件；初始化页面和双工作负载浏览器会在失败时保留截图。API 异常用例用 `events.json` 对照工单事件序号、执行轨迹和 `lab-journal.jsonl` 的实际调用。
3. 现场连不上先看 `field/prepare.log`、`field/resources.json` 与 `field/cleanup.json`。完整通过的双案回执和截图在 `workloads/`，包括接单判断、原任务线索和重启后状态。若失败，`failed-events.json` 会保留浏览器退出时采到的工单状态。
4. 查经验对照时先看 `experience-impact/receipts.json` 的判定项。中途失败也可从 `runs.json` 看已经完成的轮次、读取版本、MCP 绑定、回执序号和事务 ID。

5. 查续办先看对应目录的 `continuity.json` 和 `case-timeline.json`。对照原工单、委派记录、宿主会话和本轮请求编号。ADX 同时核对启动、员工回报、退出事件的先后。Slurm 在 `workloads/receipts.json` 同时列出重排和按原编号查账的现场记录、复验结果与事件序号。
