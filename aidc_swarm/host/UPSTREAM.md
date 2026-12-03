# 员工宿主来源

复制基线为 [WorkSwarm 453dce3054babf7f3a7000c8e57e068de01d8d2e](https://github.com/openJiuwen-ai/jiuwenswarm/tree/453dce3054babf7f3a7000c8e57e068de01d8d2e)。原许可证 Apache-2.0 与原文件声明一并保留。产品通过 openjiuwen 0.1.21 创建执行实例。

| 当前路径 | 来源、用途与本地差异 |
| --- | --- |
| 本目录下的模块及 ports | 上游 jiuwenswarm/server/jiuwenmate 下的同名文件；policy.py 为本站实现。保留持久员工、会话队列、恢复与权限回调的实现及必要构造依赖。 |
| support 下的同名目录 | 来自上游 jiuwenswarm 下对应路径。保留宿主需要的符号和必要的模块初始化。该目录不提供通用 WorkSwarm 服务入口。 |
| agent_manager、execution_driver、session_scheduler | 新增从外部注入的任务工具准备钩子与每位员工的并发策略。调度器仍负责队列、同会话串行、限流与恢复。 |
| resource_assembly、service、lark_cli_runtime | Skill 和知识的来源由 AIDC 提供；MCP 的取证范围由案件授权。此构建不从上游市场安装办公室命令行包。 |
| support/common/config、utils | 站点的路径、模型目录与策略由产品提供；兼容原站点的数据路径。 |

## 发行包里的宿主边界

本版宿主共 168 个 Python 文件，计数包含包初始化文件。保留的工具辅助模块为权限检查提供命令、路径与搜索规则；面向 Agent 的工具仍由员工配置和案件授权决定。上游工具包初始化时曾列出办公室工具、记忆服务和 Skill 市场的延迟导出，独立版仅引入实际使用的子模块。同时已去除未被调用的 KV 缓存配置、旧模型上下文、旧加密辅助代码和九个空的兼容包。

下表提到的上游文件也包含裁剪前审查过的路径。实际随包交付的文件以当前目录和 wheel 的 RECORD 为准。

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
| 下载令牌、群聊配置和 IM 锁 | 仍由部分上游构造路径引用。保留支持代码并在能真正投递时才报告送达；首版微信走独立适配器。 |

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

AIDC publishes construction-only employee versions in `service.py`. Channel refresh preserves that version. The invocation hook in `execution_driver.py` owns the effective capability list for case deliveries, including employees published before the change. The host binds its shell runtime only for specs with system operations enabled. AIDC removes Core's automatically registered history tools from the invocation-local ability manager before the first model call. Site permission overrides remain effective.

试点修复增加两处宿主差异。`execution_driver.py` 和 `execution_models.py` 允许 AIDC 在暂停期间配置变化时结束原请求，再用 Core 的确认清理接口收尾。案件层在确认清理后按最新授权排入新请求。`repository.py`、`service.py` 和 `spec_provider.py` 保存模型连接引用，采用产品注入的密钥加密员工快照。快照迁移保留旧版本指纹。发布引用明确时，密钥轮换在每轮实际请求生效。
