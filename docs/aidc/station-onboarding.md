# AIDC Swarm 从空站点接入现场

空站点只含 Swarm 的产品功能和可查看的内置资产。站点管理员在 Web 填写一份模板，工作台呈现已授权连接器实际读到的数据。下文的 Kubernetes 推理服务是独立的实验现场。

告警入口启用时默认采用观察模式。在「值班首页 → 告警接单记录」查看来源、规则版本和接单判断。确认后可将单条告警交给 HyperAgent，也可以在「站点初始化」切换为按规则自动接单。选择关闭接单时，已建工单仍可收到同一告警的更新。恢复执行继续沿用独立的审批或预授权设置。

工单对话中，点委派上的「补充线索给本任务」可向原专项任务追加信息。聊天显示线索已排队、原员工已受理及随后回报。普通输入继续向 HyperAgent 提问。员工提出待办时，从对应对话卡片回复；该回复只允许原任务继续取证。调整现场对象或处置权限时，通过 HyperAgent 重新评估。


## 现有环境接入

1. 在浏览器打开 Swarm，使用站点管理员凭据，进入「设置 → 站点初始化」。首次部署运行 `aidc-swarm init` 后，管理员凭据保存在站点数据目录的 `identities.json` 或部署人指定的 `AIDC_IDENTITIES_FILE` 中。启动命令打印工作台地址和文件位置。
2. 核对默认 DeepSeek 模型，按需改模型 ID、API 地址并填 API Key。密钥只在提交时发送，重新打开模板时仍显示空白。已测试且匹配的配置会继续使用已保存的凭据。
3. 勾选所需 MCP。可填经部署方许可的 MCP 地址，也可从预登记连接器选择已有现场范围。MCP 地址以 Swarm 后端能否访问为准。服务部署在容器时，`127.0.0.1` 指该容器自身。远端连接使用 HTTPS。本机实验允许显式许可的 loopback HTTP。
4. 选用通用 Skill、知识和员工。用 Alertmanager 时选本站告警身份；在现场通知地址填写本页的 Webhook 路径。按需要设置主班、备班、升级时限及恢复策略。
5. 点击「保存并启用」。各项目显示自己的结果。成功项可直接使用，失败项修正后重试。日常单独维护走「站点接入」「模型与凭据」「消息渠道」「Agent 团队」或「Skill 与知识」。
6. 进入「现场资源」看工具发现、现场数据和事件入口。每项有连接来源与最近采样时间。可以建议或手动更改工具的展示类别。工具类别只影响展示，取证范围和执行许可仍由连接器及站点授权决定。

部署人通过 `AIDC_MODEL_HOSTS` 配置允许连接的模型主机或来源。默认许可官方 DeepSeek 模型主机；远端模型使用 HTTPS。已有隔离演示环境可以同时配置 `AIDC_MODEL_HTTP_ORIGINS` 明确许可完整的 HTTP 来源。通过 `AIDC_MCP_ORIGINS` 配置 MCP 来源，协议、域名和端口必须一致。配置后重启，再打开模板查看许可列表。需要认证时，部署人先注入 `AIDC_PACK_TOKEN_*` 环境变量，其值是完整 Authorization 头，例如以 Bearer 开头的凭据，网页只显示引用名称。

自己填写 MCP 地址时，在「发布只读取证绑定」下添加该连接器提供的绑定 JSON。绑定固定工具、参数、对象、员工，以及工作台可以公开的字段。工具必须显式声明只读。需要告警自动派工时，加上绑定对应的告警来源和标签，并启用接单规则。需要站点批准的现场写动作时，使用部署人审阅的 `AIDC_PROVIDER_CATALOG_FILE` 和固定的动作、原编号对账、独立复验契约。

通过三个位置检查是否接通。「站点初始化」显示地址许可、认证和工具发现的结果。「现场资源」展示实际回执里的指定字段。「值班首页 → 告警接单记录」展示 Webhook 是否收到真实事件。

## 调查与现场处置

工单「调查 → 查看本次员工轨迹」能看到版本、经验候选及是否读过正文、调用参数和耗时、现场回执链接。资产标签可用 `scope:资源标识` 或 `signal:告警名` 限定适用范围。依赖连接器由本案授权决定。发布后产生的新版本需要重新发布到员工才进入新任务。旧任务的轨迹记录当时的候选和实际读取。

要接管现场，打开工单右上角「人工接管」，再在「处置与复验」审阅已有的固定动作。接管期间仅有本案批准权限的当前接管人可执行此动作。执行后退出接管，HyperAgent 安排另一位员工重新取证。若结果未知，可以记录人工线索，再按原动作编号从经配置的只读回执对账。归档后新的故障通过关联新工单处理。

## 启动独立的外部推理示例

准备一个专用 Kubernetes 测试环境和能连到它的 kubeconfig。推理 Pod 用固定版本的 llama.cpp 运行 CPU 模型，节点预先将对应的 `smollm2.gguf` 放在 `/opt/aidc-customer-model`。安装详见[外部示例清单](../../examples/k8s-inference-site/site.yaml)。

从仓库根目录执行，示例中 `LAB_RECEIVER_ORIGIN` 为 Kubernetes Pod 能访问的 Swarm 地址，`LAB_CLUSTER_CONTEXT` 是专用测试集群上下文。

```sh
export AIDC_DATA_DIR="$HOME/.local/share/aidc-swarm-review"
export AIDC_MODEL_HOSTS="你的模型主机"
uv run aidc-swarm init --tenant review
export LAB_FIELD_DIR="$AIDC_DATA_DIR/external"
export LAB_KUBECONFIG="/path/to/lab-kubeconfig"
export LAB_CLUSTER_CONTEXT="你的测试集群上下文"
export LAB_RECEIVER_ORIGIN="http://可从测试集群访问的主机:18872"
lab() {
  uv run python examples/k8s-inference-site/station_lab.py \
    --data "$LAB_FIELD_DIR" --kubeconfig "$LAB_KUBECONFIG" --context "$LAB_CLUSTER_CONTEXT" "$@"
}
lab prepare --tenant review --identities "$AIDC_DATA_DIR/identities.json" \
  --receiver "$LAB_RECEIVER_ORIGIN/api/alerts/alertmanager"
lab up
export AIDC_PROVIDER_CATALOG_FILE="$LAB_FIELD_DIR/catalog.json"
export AIDC_CUSTOMER_NAMESPACE="$(jq -r .namespace "$LAB_FIELD_DIR/field.json")"
export AIDC_CUSTOMER_KUBECONFIG="$LAB_FIELD_DIR/connector.json"
export AIDC_CUSTOMER_DEPLOYMENT=inference AIDC_CUSTOMER_PROBE=inference-probe AIDC_CUSTOMER_PROMETHEUS=prometheus
uv run aidc-swarm serve --host 0.0.0.0 --port 18872
```

打开本机的 `http://127.0.0.1:18872/#initialization`。只启用 Kubernetes，选择预登记现场 `customer-inference` 及「取证与已授权的恢复动作」，启用告警来源 `alert`。用 `lab status` 确认一次真实生成请求成功。示例中的集群侧告警会用专用凭据进入该站。

## 从告警到恢复

- 用 `lab stop-replica` 模拟服务副本归零。等告警自动建单。点首页「我的值班通知」或「运维任务」打开工单。
- 「任务与派工 → 查看本次员工轨迹」显示 HyperAgent 的专项委派、现用版本、成功读取的 Skill 和知识及其时间。用「现场回执」查看该轮实际走过的 MCP 工具和证据。
- 右边对话可补充“这是受控的意外下线，现场约定保持 1 副本”。在「交班与报告 → 值班与交接」认领、接管或交班。接管时禁止新的现场写操作，可继续只读取证。交回后在右侧审核恢复提案。
- 点「审阅并批准」及「确认批准此动作」。收到 MCP 执行回执后，等独立复验员工拿到一次新的推理返回，再点「核对独立复验并结案」。从结果卡打开复验证据和报告。
- 人工处理路径用 `lab break-probe` 制造探测 HTTP 404。值班员确认副本健康后，用 `lab restore-probe` 修正它。在同案记录人工处置，请总控派独立复验，确认后归档。
- 预授权模式由站点配置开启，并要求已登记固定操作、匹配证据和独立验收。示例的固定动作只处理该实验命名空间中的预期副本归零，自动执行记录包含实际依据。未配置预授权的提案仍由值班员批准。

## 了解默认资产

开箱可查看 5 个通用 Skill、4 份知识和 4 种 MCP 预设。Skill 采用本产品的原生 Markdown 发布方式，知识可按版本查看，并由员工按本案候选信息选读。内置经验在通用资产目录。竞品资产来源和采用说明见[来源清单](site-pack-assets.md)。新现场的数据、工单和已发布客户知识由该站接入后产生。

[逐项实测证据与工单定位](station-onboarding-acceptance.md)。

## 本机演示站保留模型配置

本机 `review` 演示站通过 `scripts/serve-review-demo.sh --host 0.0.0.0 --port 18872` 启动。项目内的 `.local/review-models.enc` 保存加密后的两条模型配置和默认选择，钥匙保存在用户的本地数据目录。已有站点模型保持当前配置，新的空站在启动前自动恢复备份。

本机演示入口在浏览器内预填站点访问凭据，用户点击「进入」完成登录。该设置由演示启动脚本开启，读取凭据的接口仅接受同源浏览器从本机 `18872` 发起的请求。

### 本机 Kubernetes 转发

可在本机 Lima 演练的 `field.json` 中设置 `api_server` 和 `local_forward`，后者记录虚拟机名（`instance`）和来宾 API 端口（`guest_port`）。将这份演练专用的 `connector.json` 指向同一个本机 HTTPS 地址。此后终端脚本和 MCP 都会用原集群的 CA 检查转发，失联时重建演练自己管理的 SSH 连接。若虚拟机本身不可用或端口被其他程序占用，终端会提示检查原因。已经发出的现场写动作仍按原回执核查。

### 将演练经验用于其他故障

内置「独立恢复复验」「运维证据规范」「恢复判定与报告规范」的 1.1 版，分别说明如何复走原用户路径、如何区分业务失败和读链路异常、如何用带时间的回执说明当前状态。在「Skill 与知识」可查看正文。已有站点可将新版经验纳入需要它的员工并发布新版本，已建工单仍保留原员工版本与归档。

系统结案使用本案约定的复验工具与对象，并按尝试开始顺序选择最新匹配的独立回执。最新同范围的尝试取证失败、有证据缺口或结果不达标时，结案会说明具体回执并要求重新取证。旧成功、别的对象的失败、晚返回的旧请求和聊天中的判断分别保留，供值班人复核。
