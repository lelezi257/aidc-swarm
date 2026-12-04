# AIDC Swarm

值班人从首页提交任务，监控也可以触发工单。HyperAgent 从本站已发布的员工中派人取证，用户在工单右侧继续追问，跟踪工具、审批、复验和交班。排班、通知与超时升级共享同一份案件台账。

## 启动一个新站点

需要 Python 3.11、uv、Node 和 npm。首次从源码构建 Web 后安装，后续可以直接分发 wheel。

```sh
(cd web && npm ci && npm run build)
uv sync --frozen --extra test
export AIDC_DATA_DIR="$HOME/.local/share/aidc-swarm"
uv run aidc-swarm init --tenant west
uv run aidc-swarm serve --port 18858
```

打开本机的 `http://127.0.0.1:18858/#initialization`，用初始化身份文件中的管理员凭据进入。在「设置 → 站点初始化」按需填写默认模板，再点「保存并启用」。模型、MCP、告警、经验和团队各项返回自己的启用状态。日常可从对应设置单独编辑。已建工单沿用原有的员工发布版本。

[从空站接入现场并演练告警恢复](docs/aidc/station-onboarding.md)包含外部 Kubernetes 推理示例的启动与复验步骤。

## 代码和交付

- `aidc_swarm/api` 组装 HTTP、身份和员工宿主。案件、动作、现场接入、告警和员工分别位于 `cases`、`actions`、`site`、`intake`、`agents`。
- [员工宿主](aidc_swarm/host/UPSTREAM.md)记录 WorkSwarm 来源和延迟依赖处理方式。[Web 基座](web/UPSTREAM.md)列出保留的原生交互及 AIDC 的扩展。
- `scripts/build-release.sh` 生成包含 Web 的 wheel 和源码包。构建 Web 后，在仓库根目录用 `docker build -f deploy/aidc/Dockerfile -t aidc-swarm:local .` 生成独立镜像。服务数据挂载到 `/data`。
- [值班操作](docs/aidc/README.md)涵盖模型、渠道、告警、现场授权、交接与备份。[验收记录](docs/aidc/review/README.md)保留了改造前版本的数据和现场边界。

[本轮独立版验收与高保真对照](docs/aidc/review/standalone/README.md)

[值班工作台设计与本次两案验收](docs/aidc/duty-workbench.md)

[一键端到端回归、环境准备和失败证据](docs/aidc/e2e-regression.md)
