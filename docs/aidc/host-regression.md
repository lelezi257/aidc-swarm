# 员工宿主回归与升级验收

这轮保留 AIDC 自有包、按目录复用 WorkSwarm 员工宿主，以及直接依赖 Agent Core 的做法。改动集中在宿主接线和默认回归。旧工单、员工快照、会话窗口和审批继续使用原存储。旧办公群、员工本机命令和个人定时任务停止运行。

- [工单派工决策](dispatch-architecture.md)解释 HyperAgent 派工、专项员工回报和重启后的职责。
- [上游 86 个测试的逐项盘点](host-upstream-tests.md)列出 20 个迁入文件、66 个排除文件，以及部分迁入文件排除的函数。
- [宿主逐文件清单](host-files.md)列出 34 个删除文件和 134 个保留文件。宿主 Python 源码净减约 9,800 行。
- [脱敏验收记录](host-regression-run.json)保留工具清单、验证回执标识、附件校验值和独立复验结果。

## 实测结果

| 检查 | 观察到的结果 |
| --- | --- |
| 默认回归，裁剪前后均先构建 Web | 两个版本均为 498 通过、1 跳过。迁入的 298 个测试函数生成 439 个 pytest 用例，全部通过。默认跳过的是需要独立站点与真实模型的用例。 |
| 真实模型派工 | 单独启动隔离站点，1 个可选用例实测通过。HyperAgent 发出两次委派，两位员工读取本案，两份报告回到总控。每次执行均有原生结束事件。 |
| 旧员工和工单升级 | 使用 AIDC 1fe6f11 创建员工与工单，切换到本轮后核对 2 份既有员工快照指纹。动作经过 Web 审批触发一次 MCP 调用；重启后由独立员工读取复验标记并结案。 |
| Skill、Memory、附件和归档 | 调用轨迹显示读取两份发布经验。Markdown 与二进制附件均通过下载校验。浏览器能打开报告并下载 Markdown。两次归档追问跨越重启，模型只收到 read_case_input。 |
| 权限暂停与凭据迁移 | 从 b700ee1 启动旧站点，验证迁移和轮换。员工暂停等待确认时撤掉现场授权，原请求结束，后续请求继续完成；被撤工具执行 0 次，7 次后续模型请求均使用轮换后的密钥。 |
| 模型和渠道设置 | 浏览器完成模型保存、工具探测、激活、启用 HyperAgent、保存企业微信配置。直属成员绑定和私聊回执由默认集成测试覆盖。 |
| 值班通知与超时升级 | 杀掉隔离站点进程后重启，通知到达测试 Webhook，超时工单交给备班，备班可认领；验证使用实际计时。 |
| 发行包 | wheel 含 134 个宿主 Python 文件，与当前目录逐文件一致。包含 WorkSwarm 底座编译的 Web 资源和宿主来源说明。 |

两类端到端验证分别使用真实模型和可控模型决策。升级、审批、复验、附件和浏览器走产品真实路径，MCP 现场用可控标记端点，命令文本由测试端点匹配，现场回执使用正式结构。值班通知送到本机测试 Webhook。真实 ADX 和真实微信设备的验证属于各自的环境验收。

## 复演

先构建 Web 并跑默认回归。在已配置隔离站点的情况下，也可以运行真实模型派工用例。

```sh
(cd web && npm ci && npm run build)
uv sync --frozen --extra test
uv run pytest -q
uv run pytest -q tests/integration/test_live_dispatch.py
```

真实模型派工从环境变量 AIDC_E2E_URL 和 AIDC_E2E_ADMIN_TOKEN 读取独立站点。升级复演从 Git 创建临时基线站点。运行浏览器检查前，为 Node 准备 Playwright 和 Chromium，必要时通过 NODE_PATH 和 CHROMIUM_EXECUTABLE 指定安装路径。

```sh
test_root=$(mktemp -d)
for revision in 1fe6f11 b700ee1; do
  mkdir -p "$test_root/$revision"
  git archive "$revision" | tar -x -C "$test_root/$revision"
  cp -R aidc_swarm/api/assets "$test_root/$revision/aidc_swarm/api/"
done

uv run python - "$test_root" <<'PY'
import json
import sys
from pathlib import Path

root = Path(sys.argv[1])
fixture = Path("tests/integration/host_regression_mcp.py").resolve()
(root / "transport.json").write_text(json.dumps({
    "transport": "stdio",
    "command": sys.executable,
    "args": [str(fixture), str(root)],
}))
PY
uv run python tests/integration/check_case_tools.py \
  --old-checkout "$test_root/1fe6f11" --connector "$test_root/transport.json" \
  --environment host-regression --browser
uv run python tests/integration/check_pilot_acceptance.py \
  --baseline "$test_root/b700ee1" --connector "$test_root/transport.json" \
  --environment host-regression --scope-only
uv run python tests/integration/check_settings_workflow.py
uv run python tests/integration/check_duty_recovery.py
```

只有独立站点和用于复演的临时文件会产生上述测试工单。
