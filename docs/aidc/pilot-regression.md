# 试点回归

在已有的单独测试环境运行。模型配置 JSON 各含 model、endpoint 和 key，ADX 配置沿用原端到端回归入口。配置文件及执行证据存于权限受控的本地目录。回归不会读取原站点的工单或使用真实生产写权限。

```sh
.venv/bin/python tests/integration/run_e2e.py --with-continuity --with-pilot-readiness \
  --model-profile /path/to/private/primary.json \
  --reviewer-profile /path/to/private/reviewer.json \
  --adx-profile /path/to/private/adx.json \
  --chromium '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome' \
  --output .local/pilot-verification
```

摘要包含仓库提交和每项证据目录。可用 `--case` 单独复跑。故障场景使用本地模型替身控制失败时序，真实模型另跑经验对照和双模型盲测。Kubernetes、Slurm 和 ADX 用例调用真实隔离组件；运行器记录清理结果。

| 工作流 | Web 入口 | 证据 |
| --- | --- | --- |
| 空站直接注册 MCP | 设置 → 站点初始化 → 添加 MCP 连接器 → 发布只读取证绑定 | 许可地址、认证、重复启用、真实回执及资源截图 |
| 值班首页与接管 | 值班首页 → 等我处理 → 工单 → 人工接管 → 处置与复验 | 首屏排序、他人审批被拒、一次外部执行、独立复验报告 |
| 调查中补充线索 | 工单 → 调查 → 专项员工 → 补充线索给本任务 | 浏览器截图、原委派与原会话、受理和执行凭证 |
| 并发审批及迟到回执 | 同一现场对象的两张工单 → 处置与复验；归档 → 工单报告 | 实际外部执行次数、关闭状态及报告摘要一致性 |
| 存储慢读与经验选择 | 工单 → 调查 → 查看本次员工轨迹，再进入处置与复验 | 同名经验按对象排除，旧版未加载，Skill 和知识实际读取，客户原文件复验 |
| 结果未知 | 处置与复验 → 记录人工核查 → 按原动作编号核查现场 | 人工文字的尝试被拒、同一执行回执、未重发和独立复验 |
| 效率盲测 | 测试运行入口 | 固定答案、工具取证、决策正确性、耗时、token 和升级决定 |

效率盲测使用隐藏答案和只读仿真证据，比较单模型、单模型加恢复证据门槛以及两种模型分别调查。这份实验记录了合成业务探测的恢复判定。Kubernetes 和 Slurm 的现场回执另行记录实际组件状态及验收时间。现场应单独验证告警脱敏、真实流量入口、未授权写入阻断、值班流程、外部通知和同一入口的恢复验收。
