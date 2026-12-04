# 员工宿主来源

复制基线为 [WorkSwarm 453dce3054babf7f3a7000c8e57e068de01d8d2e](https://github.com/openJiuwen-ai/jiuwenswarm/tree/453dce3054babf7f3a7000c8e57e068de01d8d2e)。原许可证 Apache-2.0 与原文件声明一并保留。产品通过 openjiuwen 0.1.21 创建执行实例。

| 当前路径 | 来源、用途与本地差异 |
| --- | --- |
| 本目录下的模块及 ports | 上游 jiuwenswarm/server/jiuwenmate 下的同名文件；policy.py 为本站实现。保留持久员工、会话队列、恢复与权限回调的实现及必要构造依赖。 |
| support 下的同名目录 | 来自上游 jiuwenswarm 下对应路径。保留宿主需要的符号和必要的模块初始化。该目录不提供通用 WorkSwarm 服务入口。 |
| agent_manager、execution_driver、session_scheduler | 新增从外部注入的任务工具准备钩子与每位员工的并发策略。调度器仍负责队列、同会话串行、限流与恢复。 |
| agent_manager、recovery_service | 工单入口可选择封存进程崩溃时未完的请求，由案件台账按原会话恢复缺失的调查。不重放旧工具调用。其他调用方继续使用原有恢复行为。 |
| resource_assembly、service | Skill 和知识的来源由 AIDC 提供；MCP 的取证范围由案件授权。此构建不从上游市场安装办公室命令行包。 |
| support/common/config、utils | 站点的路径、模型目录与策略由产品提供；兼容原站点的数据路径。 |

## 发行包里的宿主边界

本发行保留 134 个 Python 文件，计数包含包初始化文件。对照开工版本 `1fe6f11` 移除 34 个文件，包括本机 Shell、旧员工办公工具、旧群读工具和上游个人定时任务。应用继续直接依赖 Agent Core，业务代码通过注入点接入宿主。工作区与权限辅助类仍服务旧数据读取和策略校验。

[宿主保留和裁除逐文件清单](../../docs/aidc/host-files.md)说明用途和兼容边界。[WorkSwarm 86 个测试的盘点](../../docs/aidc/host-upstream-tests.md)记录迁入和排除的用例。[工单派工决策](../../docs/aidc/dispatch-architecture.md)解释了为何由产品层管理工单和派工。[本轮验收](../../docs/aidc/host-regression.md)说明如何复演。

下表记录历史源文件及当时审查过的函数。已删除路径仍列在历史记录中，当前发行内容以清单和 wheel 的 RECORD 为准。

## 函数内导入的处理

下表按用途归类。后面的清单按原始文件逐条列出导入调用点，包括直接宿主和依赖连带入的模块。源码数量随统计口径变化，验收基于真实调用。

| 上游延迟依赖 | 本产品的选择与验证方式 |
| --- | --- |
| 自动权限配置、审阅器、中断拦截器 | 保留三条入口及支持代码；每次执行使用已发布的策略。运维默认策略放行指定只读工具，越权仍由站点权限及宿主拦截。 |
| 扩展模板查询 | 使用 AIDC 的员工定义和持久版本；不查应用市场。 |
| 安装状态、安装器、安装端口 | 此发行不安装飞书 CLI 或市场扩展。独立网关通过 agent-gateway 提供受支持的渠道。 |
| 默认模型、模型目录和推理参数 | 模型由本站密钥库提供；保留 Agent Core 的模型解析。浏览器保存、探测、启用、员工发布链路有回归。 |
| 分词器与上下文 | 保留启动和历史读取路径；可选分词资源按宿主规则选取。 |
| 全局配置及目录 | 替换全局 YAML 依赖，保留旧数据卷和租户作用域的读取。 |
| MCP 状态、凭据、Skill/知识目录 | 资源从本站目录冻结到员工版本。现场 tool 由 AIDC 注入，以工单和资源绑定限制读取和处置。 |
| 下载令牌、群聊配置和 IM 锁 | 下载标识只用于旧宿主视图。群聊接线和 IM 锁已移除，历史会话窗口代次继续用于权限恢复。微信走独立适配器。 |

升级时先在上游提交上查同名文件，再逐个审查被替换的导入和钩子；最后运行版本冻结、正式模型派工、权限、渠道、断电恢复和浏览器回归。

### 原始宿主函数内引用

| 文件 | 函数 | 原依赖 |
| --- | --- | --- |
| `agent_manager.py` | `_file_view` | `jiuwenswarm.common.file_download_token` |
| `dingtalk_group_events.py` | `handle_group_change` | `jiuwenswarm.common.config` |
| `dingtalk_group_events.py` | `handle_group_change` | `jiuwenswarm.common.im_binding_lock` |
| `dingtalk_inbound.py` | `_handle` | `jiuwenswarm.common.im_binding_lock` |
| `dingtalk_inbound.py` | `_handle_bound_event` | `jiuwenswarm.common.config` |
| `dingtalk_inbound.py` | `configured_dingtalk_bindings` | `jiuwenswarm.common.config` |
| `execution_driver.py` | `_prepare_runtime_spec` | `jiuwenswarm.server.aidc.runtime` |
| `feishu_group_fanout.py` | `_query_feishu_members` | `jiuwenswarm.common.config` |
| `feishu_group_fanout.py` | `configured_feishu_bindings` | `jiuwenswarm.common.config` |
| `lark_cli_runtime.py` | `__init__` | `jiuwenswarm.common.config` |
| `lark_cli_runtime.py` | `_acquire_package` | `jiuwenswarm.server.runtime.marketplace.hub_asset_installer` |
| `lark_cli_runtime.py` | `_acquire_package` | `jiuwenswarm.server.runtime.marketplace.hub_asset_port` |
| `lark_cli_runtime.py` | `_acquire_package` | `jiuwenswarm.server.runtime.marketplace.hub_install_state` |
| `output_files.py` | `list_artifacts` | `jiuwenswarm.common.file_download_token` |
| `permission_runtime.py` | `build` | `jiuwenswarm.agents.harness.common.rails.permissions.auto_config` |
| `permission_runtime.py` | `build` | `jiuwenswarm.agents.harness.common.rails.permissions.auto_reviewer` |
| `permission_runtime.py` | `build` | `jiuwenswarm.agents.harness.common.rails.permissions.permission_interrupt_rail` |
| `resource_assembly.py` | `_agent_template_roots` | `jiuwenswarm.common.utils` |
| `resource_assembly.py` | `_connector_configs` | `jiuwenswarm.common.mcp_config` |
| `resource_assembly.py` | `_connector_skills` | `jiuwenswarm.server.runtime.mcp.state_store` |
| `resource_assembly.py` | `_installed_hub_package_id` | `jiuwenswarm.server.runtime.marketplace.hub_install_state` |
| `resource_assembly.py` | `_plugin_packages_root` | `jiuwenswarm.common.utils` |
| `resource_assembly.py` | `_plugin_records` | `jiuwenswarm.common.utils` |
| `resource_assembly.py` | `_skill_roots` | `jiuwenswarm.common.utils` |
| `resource_assembly.py` | `connector` | `jiuwenswarm.server.runtime.mcp.credential` |
| `resource_assembly.py` | `connector` | `jiuwenswarm.server.runtime.mcp.state_store` |
| `service.py` | `__init__` | `jiuwenswarm.common.config` |
| `service.py` | `_catalog` | `jiuwenswarm.runtime.model_catalog` |
| `service.py` | `_permission_snapshot` | `jiuwenswarm.agents.harness.common.rails.permissions.auto_config` |
| `service.py` | `_permission_snapshot` | `jiuwenswarm.common.config` |
| `service.py` | `default_data_dir` | `jiuwenswarm.common.utils` |
| `service.py` | `formal_context_engine` | `jiuwenswarm.server.runtime.tokenizer_service` |
| `service.py` | `resolve` | `jiuwenswarm.common.reasoning_injector` |
| `service.py` | `resolve` | `jiuwenswarm.runtime.model_catalog` |
| `service.py` | `show_agent_template` | `jiuwenswarm.server.runtime.extension_package_manager` |
| `welink_inbound.py` | `_welink_section` | `jiuwenswarm.common.config` |

### Case tool authorization

AIDC 发布只启用构造能力的员工版本。调用前的产品钩子会核对工单授权，旧员工快照也经过同一钩子。调用级能力表中剔除 Core 自动注册的历史工具。宿主不再绑定本机 Shell 或群读取端口。旧书签、审批和回执依然能读取，需要实时验证群成员身份的旧转发停止。

试点修复增加两处宿主差异。`execution_driver.py` 和 `execution_models.py` 允许 AIDC 在暂停期间配置变化时结束原请求，再用 Core 的确认清理接口收尾。案件层在确认清理后按最新授权排入新请求。`repository.py`、`service.py` 和 `spec_provider.py` 保存模型连接引用，采用产品注入的密钥加密员工快照。快照迁移保留旧版本指纹。发布引用明确时，密钥轮换在每轮实际请求生效。
