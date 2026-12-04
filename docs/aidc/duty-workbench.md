# 值班工作台更新与验收

这次更新从现版 a8c1e73 和本地模型接入修复 e17fcaf 出发。高保真原型用两种故障验证同一套导航和操作。正式实现从实际告警、派工、动作和权限取得状态。

## 原有功能的位置

| 现版能力 | 更新后的入口 | 验收 |
| --- | --- | --- |
| 全厂总览、业务域、可派团队、事件搜索 | 值班首页下方组件、运维任务 | 首页和队列导航 |
| 现场资源、人工新任务和全局问总控 | 原导航和顶部入口 | 从新任务进入任意工单 |
| 模型与凭据、站点接入、微信和企业微信 | 原生 WorkSwarm 设置 | 模型测试、设为默认、站点和渠道表单 |
| 可配置 Agent 团队、Skill 与知识 | 原导航，工单保留员工版本及文档读取轨迹 | 员工与经验页、轨迹 |
| 排班、主动通知、超时升级 | 站点接入配置、值班首页通知 | 控制台和实际超时回归 |
| 证据、源数据、受限原件、原始运行轨迹 | 工单证据、调查和交班报告页签，从共享对话可直达 | 证据及附带权限回归 |
| 人工接管、View/Edit、审批资格 | 工单顶部、处置与复验、值班与交接 | 接管、角色权限、审批和撤权 |
| 动作核查、独立复验、交班、复盘和附件下载 | 工单处置与复验、交班与报告，首页和对话推荐 | 两案浏览器及下载 |
| 已归档工单的追问与报告 | 工单原共享对话及报告入口 | 原生浏览器和升级回归 |

## 高保真对照

[已确认的交互原型](/Users/lzc/.codex/visualizations/2026/12/03/01a23b78-03c1-7700-b237-be8dc2e7ceb7/aidc-duty-workspace.html)

| 已确认的交互 | 本版如何运作 | 设计参考 |
| --- | --- | --- |
| 值班首页突出“等我处理” | 用认领、审批授权、接班和复验记录计算待办。点推荐直达本案对应位置，读者看到的是查看类推荐。 | [Azure SRE Agent Operations Hub](https://learn.microsoft.com/en-us/azure/sre-agent/operations-hub) |
| 持续对话，显式展示 HyperAgent 派工 | 右侧对话持续显示真实的派工、员工回报、证据和决策。切换左侧调查、证据、处置或交班时，右侧保留对话。 | [AWS EKS 事件响应中的调查流程](https://aws.amazon.com/blogs/architecture/ai-powered-event-response-for-amazon-eks/#AWS_DevOps_Agent_Investigation_workflow) |
| 点击回报可核对现场证据并追问 | 从共享对话打开精确回执。追问发送给 HyperAgent，可按编号读本案的共享证据。Skill 和 Memory 的实际读取出现在员工轨迹里。 | [Google Cloud Assist 调查详情](https://docs.cloud.google.com/cloud-assist/create-investigation#review_an_investigation) |
| 先审提案，再确认动作 | 处置页显示对象、影响、风险、退路和验收条件。确认审批仍由本案授权成员操作。 | [AWS Ops Agent 处置方案](https://docs.aws.amazon.com/devopsagent/latest/userguide/production-operations-mitigation-plans-index.html) |
| 区分已发出、结果未知与业务恢复 | 结果未知时，可以查看原编号并查询只读日志。独立员工重新取证，符合已冻结条件后才出现复验通过的推荐。 | [NVIDIA Recovery 作业恢复](https://developer.nvidia.com/blog/keep-distributed-training-running-with-automated-workload-recovery) |
| 下一班接着同一张工单 | 交班说明和待核查原编号随工单交接。接班人用自己的账户确认，验证报告及附件继续可访问。 | [Azure SRE Agent 调查线程共享](https://learn.microsoft.com/en-us/azure/sre-agent/incident-response#share-investigation-threads) |

交互参考用于评审。正式页面使用真实账号和案件日志。告警按现有站点规则自动进入 HyperAgent，值班人员认领后负责审批、跟进和交班。实验在处置后、复验前交班，Slurm 工单在回执未知时交班。交班和复验两个入口允许按现场需要调整顺序。

## 怎样在 Web 核对

1. 从「值班首页」的「等我处理」打开工单。推荐按钮会打开需要处理的位置，用户在面板里确认后才发生认领、审批或接班。
2. 在右侧共享对话看总控委派和员工回报。点「查看这次派工轨迹」，可展开实际加载的 Skill 与 Memory。点「查看证据 #编号」，左侧直接展开对应回执。「追问这条证据」会生成带编号的草稿，发送后由 HyperAgent 读取该编号。
3. 在「处置与复验」看审批前冻结的对象、退路、验收来源和验收条件。接班人可从「交班与报告」确认接班。对账从「按原动作编号核查现场」进入，只查询原动作。
4. 独立复验满足条件后，可从同一张工单签收结案。在对话里点「打开验证报告」，可回看关联记录并下载附档。归档后的追问沿用同一对话。

## 如何重跑两案

准备已运行的 Lima Kubernetes 验收 VM `aidc-customer-k8s` 和其中的只读小模型 `/opt/aidc-customer-model/smollm2.gguf`。可用原有 [推理验收环境说明](../../examples/k8s-inference-site/README.md) 初始化。需要 Docker Desktop、带 Playwright 的 Node 环境，以及 `CHROMIUM_EXECUTABLE` 指向的 Chromium 可执行文件。

```sh
npm --prefix web run build
job=$(sh tests/integration/prepare_duty_lab.sh up)
uv run --extra test python tests/integration/check_duty_workbench.py --job "$job" --artifacts /tmp/aidc-duty-proof
sh tests/integration/prepare_duty_lab.sh down
```

该脚本创建单独的 Kubernetes 命名空间和带有专用标签的 Slurm 容器。Slurm 的 CPU 训练示例记录真实检查点，第一轮根据实验标记停在同一步，续训仍需调度器真正重排并加载原检查点。独立工具检查重启次数、加载的步数和当前进度。推理端由真实服务生成文本，先从 Prometheus 看到失败告警，再由 Alertmanager 把两条告警送入工作台。浏览器测试固定模型的决策以便复测，员工宿主、MCP 连接及现场操作使用真实链路。Docker 容器为启用 Slurm cgroup 在本机实验中使用私有 cgroup 和特权模式，无宿主机目录挂载。

## 2026-12-04 验收记录

使用三种真实登录身份。operator 负责审批和发起交班，relief 负责接班并签收复验，observer 只查看。observer 在 Web 看不到审批入口，直接请求结案返回 403。两个工单均通过告警触发，从值班首页认领，核对了总控派工、默认展开的员工回报、Skill 和 Memory 读取、按原编号追问、人工审批、独立复验、交接、归档引用和附件下载。

| 验收对象 | 实测结果 | 证据 |
| --- | --- | --- |
| 值班首页和两类工单 | 两条告警产生独立工单，同一套界面显示各自的真实现场对象、待办与权限。 | [值班首页](review/duty-workbench/duty-home.png) |
| Kubernetes CPU 推理工单 OPS-8c0ec720 | 取证回执 #12 显示副本为 0，生成请求失败。值班员审批恢复一个副本，接班后由独立员工拿到新的生成响应。回执 #45 为 HTTP 200，报告 #51 归档。 | [按编号追问证据](review/duty-workbench/inference-evidence.png)，[结案和报告](review/duty-workbench/inference-archive.png) |
| Slurm 训练工单 OPS-3a3fb066 | 检查点停在第 1 步。动作 #62 下发后 MCP 连接中断，#63 记录结果未知。relief 在 #65 接班，#66 只读查原动作编号，外部日志证明实际重排一次。回执 #73 证明从第 1 步加载后推进到第 3 步，报告 #79 归档。 | [接班时核对原编号](review/duty-workbench/training-handoff-unknown.png)，[独立验证报告](review/duty-workbench/training-archive.png) |
| 移动端和持续对话 | Chrome 在 1144×802 和 390×844 两个视口进行检查，对话栏铺到视口底部，页面无横向溢出。切换两个工单时，草稿分别保留，报告中的证据锚点可打开。额外用两个证据对象验证，筛到其他对象后仍能从对话重新打开同一条证据。 | [浏览器验收脚本](../../tests/integration/check_duty_workbench.cjs) |

[两案机器可核对的原始回执](review/duty-workbench/receipts.json)，包含工单编号、派工工具、Skill 和 Memory 的读取、签收人、恢复证据、附件摘要及 Slurm 外部动作日志。

回归检查通过。默认 pytest 为 505 通过，跳过一个需独立配置的真实模型用例。该真实模型用例另外运行通过，验证总控选择两个专项员工并收到各自的回报。原生设置的浏览器回归覆盖模型测试、设为默认、启动 HyperAgent 和保存企业微信配置。排班回归使用真实计时并杀掉后重启服务，60 秒到期主动通知备班。冷却站模拟回归另外验证方案退回、补查后重提、审批、交接和复验。前端构建与带前端资产的 Python wheel 打包成功。

此次通过的是隔离试验。现场需要验收实际 GPU 或 NPU 多节点训练、客户生产告警和连接器、真实渠道送达，以及真实模型连续完成故障定位和方案选择的稳定性。两案的浏览器流程采用可重复的模型决策，Kubernetes 推理、Slurm 调度器和 MCP 接口使用实际运行的试验资源。
