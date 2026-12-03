# Kubernetes 推理现场示例

这个示例为 AIDC Swarm 提供一个可制造故障的客户现场。它独立运行 Kubernetes CPU 推理服务、请求探测、Prometheus 和 Alertmanager。

| 文件 | 用途 |
| --- | --- |
| `site.yaml` | 部署推理服务和观测组件，并创建示例连接器的 Kubernetes 权限 |
| `probe.py`、`prometheus.yml`、`inference.rules.yml` | 持续发出实际生成请求、记录结果并触发告警 |
| `mcp_server.py` | 通过受限的 Kubernetes 凭据提供查询、恢复副本和推理复验工具 |
| `catalog.py` | 为指定站点生成候选连接配置，由管理员在 Swarm 中选择员工并发布 |
| `set_receiver.py`、`lab.sh` | 管理本地实验的告警目标，查看状态和制造故障 |

`catalog.py --tenant <站点>` 生成的配置引用同目录的 MCP 入口。不再使用旧目录生成候选连接。已发布的版本会校验传输配置和工具授权。若有未结案事件绑定了原版本，现场部署应保留原启动路径，待该批案件结束后再切换连接。

[操作指南](../../docs/aidc/customer-site.md)记录从空白站点配置到恢复结案的操作步骤。验收脚本位于 `tests/integration/`。
