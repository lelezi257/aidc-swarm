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
