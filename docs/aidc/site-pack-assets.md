# AIDC 站点能力包的公开资产来源

以下固定到审阅过的提交。用户在 Web 安装 AIDC 能力包时，套用本站角色和资源授权。外部服务和后台仍由其各自运行环境提供。

| 来源与许可 | 可核对的原始资产 | 在 AIDC 中的使用 |
| --- | --- | --- |
| NVIDIA AI Factory Operations Agent · Apache-2.0 | [Slurm Skill](https://github.com/NVIDIA/AI-Factory-Operations-Agent/blob/36b292dd74a6840b6b2f378dd519fbdaae3f6b30/helm/mosaic-stack/files/openclaw-seed/skills/slurm/SKILL.md)、[Observability Skill](https://github.com/NVIDIA/AI-Factory-Operations-Agent/blob/36b292dd74a6840b6b2f378dd519fbdaae3f6b30/helm/mosaic-stack/files/openclaw-seed/skills/observability/SKILL.md)、[安装配置](https://github.com/NVIDIA/AI-Factory-Operations-Agent/blob/36b292dd74a6840b6b2f378dd519fbdaae3f6b30/docs/installation.md) · [许可](https://github.com/NVIDIA/AI-Factory-Operations-Agent/blob/36b292dd74a6840b6b2f378dd519fbdaae3f6b30/LICENSE) | 推理 Skill 吸收先取专用证据、检查其适用范围、逐项记录证据缺口的组织方法。连接器预设沿用单独配置模块和认证身份的做法。上游工具名绑定 OpenClaw，Kubernetes 与 ADX 实验保留 AIDC 的权限和执行链。 |
| AWS DevOps Agent Tools · Apache-2.0 | [EKS Skill](https://github.com/aws/tools-for-devops-agent/blob/7405c8814ca1b2807dc632fde94e964a5549435b/skills/aws-eks-healthdashboard/SKILL.md)、[Confluence 同步提示](https://github.com/aws/tools-for-devops-agent/blob/7405c8814ca1b2807dc632fde94e964a5549435b/custom-agents/confluence-memory-sync/SYSTEM_PROMPT.md)、[告警模板](https://github.com/aws/tools-for-devops-agent/blob/7405c8814ca1b2807dc632fde94e964a5549435b/cloudformation/devops-agent-alarm-investigations/devops-agent-alarm-investigations.yaml) · [许可](https://github.com/aws/tools-for-devops-agent/blob/7405c8814ca1b2807dc632fde94e964a5549435b/LICENSE) | 能力包据此记录角色、Skill 入口、独立知识来源和版本。AIDC 发布时写入自己的 Skill/Memory 库。源码中的 Confluence 示例依赖 AWS Agent Space 的工具协议和 Confluence 权限，移植需要增加内容读取和同步适配。AWS Web、托管记忆和调查服务由 AWS 独立提供。 |
| Google GKE MCP · Apache-2.0 | [安装与边界](https://github.com/GoogleCloudPlatform/gke-mcp/blob/ba1ab40ff22b57bcfa6af4f552eda4edcc5c4a4d/README.md)、[K8s 日志工具](https://github.com/GoogleCloudPlatform/gke-mcp/blob/ba1ab40ff22b57bcfa6af4f552eda4edcc5c4a4d/pkg/tools/k8s/logs.go) · [许可](https://github.com/GoogleCloudPlatform/gke-mcp/blob/ba1ab40ff22b57bcfa6af4f552eda4edcc5c4a4d/LICENSE) | 借鉴认证与目标分离、把日志作为可独立复用工具的组织。GKE MCP 可作为单独 MCP 服务接入有 Google 身份的实验站点。官方仓库注明实验用途，通用 Kubernetes 包用现有站点限定工具。 |
| Grafana MCP · Apache-2.0 | [只读开关和凭据参数](https://github.com/grafana/mcp-grafana/blob/db0a1f773d3bf9ca99f41be4e1ced9d917f5905f/README.md) · [许可](https://github.com/grafana/mcp-grafana/blob/db0a1f773d3bf9ca99f41be4e1ced9d917f5905f/LICENSE) | 通过 MCP 直接使用官方实现。实测运行固定镜像版本 `2.4.0`。预设采用 `query_prometheus`、`query_loki_logs`，每次取证只调用站点发布的固定查询，先用只读服务账号和工具发现核对实际权限。 |

能力包中采用自主编写的中文排查和复验资产。文档正文遵循 AIDC 的工具语义，内容不会把第三方产品的写权限随包带给客户。遇到客户自己的监控查询、数据源和敏感字段限制，由站点管理员核对授权范围后发布。

## 通用站点模板的复用

- 通用多源取证和恢复 Skill 采用上表 NVIDIA Observability 的组织思路，以工具取证、证据缺口和现场复验作为编写结构。正文由 AIDC 编写。
- 通用经验把 Skill 的步骤和知识的判断口径分别发布。参考上表 AWS 的版本与来源组织。AIDC 的运行侧使用自己的原生经验读取与轨迹。
- 连接器的范围和读写发布采用上表 Google GKE MCP 的身份与目标分离思路。Prometheus 和 Loki 可按上一节接入官方 Grafana MCP。Kubernetes 示例和 ADX 则使用仓库内相应的受限适配器。
