# AIDC 员工宿主交付清单

与本轮开工时的 AIDC `1fe6f11` 对照。只统计 `aidc_swarm/host/` 中版本跟踪的 Python 文件，包括包初始化文件。WorkSwarm 来源和许可见 [UPSTREAM.md](../../aidc_swarm/host/UPSTREAM.md)。

本轮从 168 个文件减为 134 个文件，删除 34 个。本表按文件记录用途。保留的兼容模块仍可由共享代码或回归引用，AIDC 对外提供工单用的入口。

## 去掉的文件

| 原路径 | 删除依据 |
| --- | --- |
| `agent_mail_runtime.py` | 移除个人员工邮箱状态和收发工具。 |
| `agent_mail_tool.py` | 移除个人员工邮箱状态和收发工具。 |
| `bash_runtime.py` | 移除宿主 Shell、办公室工具和全局注入补丁。受批的命令由 ADX 接口处理。 |
| `cached_group_content.py` | 移除向员工发放的上游群搜索、附件分享和群会话工具。过往数据保留在原存储。 |
| `cli_group_commands.py` | 移除向员工发放的上游群搜索、附件分享和群会话工具。过往数据保留在原存储。 |
| `cli_group_sharing.py` | 移除向员工发放的上游群搜索、附件分享和群会话工具。过往数据保留在原存储。 |
| `conversation_search.py` | 移除向员工发放的上游群搜索、附件分享和群会话工具。过往数据保留在原存储。 |
| `dingtalk_cli_runtime.py` | 移除旧员工宿主的渠道接线、安装、登录和办公室运行。站点渠道由 Agent Gateway 和产品的通知队列接入。 |
| `dingtalk_cli_tool.py` | 移除旧员工宿主的渠道接线、安装、登录和办公室运行。站点渠道由 Agent Gateway 和产品的通知队列接入。 |
| `dingtalk_group_events.py` | 移除旧员工宿主的渠道接线、安装、登录和办公室运行。站点渠道由 Agent Gateway 和产品的通知队列接入。 |
| `dingtalk_inbound.py` | 移除旧员工宿主的渠道接线、安装、登录和办公室运行。站点渠道由 Agent Gateway 和产品的通知队列接入。 |
| `feishu_group_fanout.py` | 移除旧员工宿主的渠道接线、安装、登录和办公室运行。站点渠道由 Agent Gateway 和产品的通知队列接入。 |
| `group_access.py` | 移除旧员工宿主的渠道接线、安装、登录和办公室运行。站点渠道由 Agent Gateway 和产品的通知队列接入。 |
| `group_directory.py` | 移除向员工发放的上游群搜索、附件分享和群会话工具。过往数据保留在原存储。 |
| `group_search_cursor_repository.py` | 移除向员工发放的上游群搜索、附件分享和群会话工具。过往数据保留在原存储。 |
| `lark_cli_runtime.py` | 移除旧员工宿主的渠道接线、安装、登录和办公室运行。站点渠道由 Agent Gateway 和产品的通知队列接入。 |
| `ports/group_chat.py` | 移除向员工发放的上游群搜索、附件分享和群会话工具。过往数据保留在原存储。 |
| `presentation_package.py` | 移除宿主 Shell、办公室工具和全局注入补丁。受批的命令由 ADX 接口处理。 |
| `scheduled_requests.py` | 退出上游个人定时任务执行。旧记录保留，AIDC 值班排班和升级使用产品层。 |
| `session_artifact_sharing.py` | 移除向员工发放的上游群搜索、附件分享和群会话工具。过往数据保留在原存储。 |
| `support/agents/harness/common/prompt/__init__.py` | 移除宿主 Shell、办公室工具和全局注入补丁。受批的命令由 ADX 接口处理。 |
| `support/agents/harness/common/prompt/shell_environment.py` | 移除宿主 Shell、办公室工具和全局注入补丁。受批的命令由 ADX 接口处理。 |
| `support/common/im_binding_lock.py` | 移除旧员工宿主的渠道接线、安装、登录和办公室运行。站点渠道由 Agent Gateway 和产品的通知队列接入。 |
| `support/common/mcp_package_manifest.py` | 移除安装和运行旧 CLI 扩展的支撑文件。现场 MCP 连接继续由 AIDC 管理。 |
| `support/runtime/cron/__init__.py` | 退出上游个人定时任务执行。旧记录保留，AIDC 值班排班和升级使用产品层。 |
| `support/runtime/cron/cron_expr.py` | 退出上游个人定时任务执行。旧记录保留，AIDC 值班排班和升级使用产品层。 |
| `support/server/runtime/mcp/__init__.py` | 移除安装和运行旧 CLI 扩展的支撑文件。现场 MCP 连接继续由 AIDC 管理。 |
| `support/server/runtime/mcp/cli_driver.py` | 移除安装和运行旧 CLI 扩展的支撑文件。现场 MCP 连接继续由 AIDC 管理。 |
| `support/server/runtime/mcp/package_manifest.py` | 移除安装和运行旧 CLI 扩展的支撑文件。现场 MCP 连接继续由 AIDC 管理。 |
| `vision_runtime.py` | 移除宿主 Shell、办公室工具和全局注入补丁。受批的命令由 ADX 接口处理。 |
| `welink_inbound.py` | 移除旧员工宿主的渠道接线、安装、登录和办公室运行。站点渠道由 Agent Gateway 和产品的通知队列接入。 |
| `welink_office_settings.py` | 移除旧员工宿主的渠道接线、安装、登录和办公室运行。站点渠道由 Agent Gateway 和产品的通知队列接入。 |
| `welink_office_tool.py` | 移除旧员工宿主的渠道接线、安装、登录和办公室运行。站点渠道由 Agent Gateway 和产品的通知队列接入。 |
| `workspace_relative_tools.py` | 移除宿主 Shell、办公室工具和全局注入补丁。受批的命令由 ADX 接口处理。 |

## 随宿主保留的文件

| 相对路径 | 用途 |
| --- | --- |
| [`__init__.py`](../../aidc_swarm/host/__init__.py) | 包入口 · 保留对应 Python 包的初始化及上游模块导入。 |
| [`agent_manager.py`](../../aidc_swarm/host/agent_manager.py) | 运行路径 · 持久化请求与会话、并发调度、执行生命周期。 |
| [`budget_repository.py`](../../aidc_swarm/host/budget_repository.py) | 运行路径 · 每轮预算与用量、事件原子提交。 |
| [`cli_group_snapshot.py`](../../aidc_swarm/host/cli_group_snapshot.py) | 兼容保留 · 上游事件、回执、群/审批记录的类型和读取，供共享宿主及旧记录回归。站点通过案件出站队列发送。 |
| [`conversation_archive.py`](../../aidc_swarm/host/conversation_archive.py) | 兼容保留 · 上游事件、回执、群/审批记录的类型和读取，供共享宿主及旧记录回归。站点通过案件出站队列发送。 |
| [`conversation_resources.py`](../../aidc_swarm/host/conversation_resources.py) | 兼容保留 · 无 AIDC 运行入口，保留上游已确认回执的归档回归，验证归档失败重试不会重发。 |
| [`delivery_notices.py`](../../aidc_swarm/host/delivery_notices.py) | 兼容保留 · 上游事件、回执、群/审批记录的类型和读取，供共享宿主及旧记录回归。站点通过案件出站队列发送。 |
| [`delivery_service.py`](../../aidc_swarm/host/delivery_service.py) | 兼容保留 · 上游事件、回执、群/审批记录的类型和读取，供共享宿主及旧记录回归。站点通过案件出站队列发送。 |
| [`dropped_stream_retry.py`](../../aidc_swarm/host/dropped_stream_retry.py) | 运行路径 · 兼容模型端流式中断，避免损坏单轮结果。 |
| [`employee_permission_rail.py`](../../aidc_swarm/host/employee_permission_rail.py) | 权限边界 · 运行时核对当前工单工具权限，保留宿主统一的策略接口。 |
| [`execution_control_service.py`](../../aidc_swarm/host/execution_control_service.py) | 运行及恢复 · 保留上游请求取消、失败收敛、通知模型与重启规则。 |
| [`execution_driver.py`](../../aidc_swarm/host/execution_driver.py) | 运行路径 · 持久化请求与会话、并发调度、执行生命周期。 |
| [`execution_models.py`](../../aidc_swarm/host/execution_models.py) | 运行路径 · 持久化请求与会话、并发调度、执行生命周期。 |
| [`execution_repository.py`](../../aidc_swarm/host/execution_repository.py) | 运行路径 · 持久化请求与会话、并发调度、执行生命周期。 |
| [`failure_notices.py`](../../aidc_swarm/host/failure_notices.py) | 运行及恢复 · 保留上游请求取消、失败收敛、通知模型与重启规则。 |
| [`group_chat_repository.py`](../../aidc_swarm/host/group_chat_repository.py) | 兼容保留 · 上游事件、回执、群/审批记录的类型和读取，供共享宿主及旧记录回归。站点通过案件出站队列发送。 |
| [`group_collaboration.py`](../../aidc_swarm/host/group_collaboration.py) | 兼容保留 · 上游事件、回执、群/审批记录的类型和读取，供共享宿主及旧记录回归。站点通过案件出站队列发送。 |
| [`group_share_content.py`](../../aidc_swarm/host/group_share_content.py) | 兼容保留 · 上游事件、回执、群/审批记录的类型和读取，供共享宿主及旧记录回归。站点通过案件出站队列发送。 |
| [`group_share_repository.py`](../../aidc_swarm/host/group_share_repository.py) | 窗口兼容 · 保存历史窗口代次，继续校验旧确认。留存旧授予和快照读取，缺少现场群成员校验的旧分享不能投递。 |
| [`group_sharing_service.py`](../../aidc_swarm/host/group_sharing_service.py) | 窗口兼容 · 保存历史窗口代次，继续校验旧确认。留存旧授予和快照读取，缺少现场群成员校验的旧分享不能投递。 |
| [`models.py`](../../aidc_swarm/host/models.py) | 运行路径 · 定义及发布员工、快照冻结、数据兼容和 Agent Core 的运行描述。 |
| [`output_files.py`](../../aidc_swarm/host/output_files.py) | 运行及兼容 · 事件提交时校验旧文件交付的路径、内容和摘要。当前新附件由工单侧持久化。 |
| [`permission_approval_repository.py`](../../aidc_swarm/host/permission_approval_repository.py) | 运行路径 · 会话窗口存取、权限暂停、相同窗口版本的确认与恢复。 |
| [`permission_cleanup.py`](../../aidc_swarm/host/permission_cleanup.py) | 运行路径 · 会话窗口存取、权限暂停、相同窗口版本的确认与恢复。 |
| [`permission_replies.py`](../../aidc_swarm/host/permission_replies.py) | 兼容保留 · 上游事件、回执、群/审批记录的类型和读取，供共享宿主及旧记录回归。站点通过案件出站队列发送。 |
| [`permission_runtime.py`](../../aidc_swarm/host/permission_runtime.py) | 权限边界 · 运行时核对当前工单工具权限，保留宿主统一的策略接口。 |
| [`policy.py`](../../aidc_swarm/host/policy.py) | 权限边界 · 运行时核对当前工单工具权限，保留宿主统一的策略接口。 |
| [`ports/__init__.py`](../../aidc_swarm/host/ports/__init__.py) | 包入口 · 保留对应 Python 包的初始化及上游模块导入。 |
| [`ports/budget.py`](../../aidc_swarm/host/ports/budget.py) | 运行路径 · 每轮预算与用量、事件原子提交。 |
| [`ports/commit.py`](../../aidc_swarm/host/ports/commit.py) | 运行路径 · 每轮预算与用量、事件原子提交。 |
| [`ports/window_backend.py`](../../aidc_swarm/host/ports/window_backend.py) | 运行路径 · 会话窗口存取、权限暂停、相同窗口版本的确认与恢复。 |
| [`ports/workspace_access.py`](../../aidc_swarm/host/ports/workspace_access.py) | 运行及兼容 · 装配发布版本的 Skill 和知识，保留旧工作区作用域及路径检查。 |
| [`recovery_service.py`](../../aidc_swarm/host/recovery_service.py) | 运行及恢复 · 保留上游请求取消、失败收敛、通知模型与重启规则。 |
| [`repository.py`](../../aidc_swarm/host/repository.py) | 运行路径 · 定义及发布员工、快照冻结、数据兼容和 Agent Core 的运行描述。 |
| [`resource_assembly.py`](../../aidc_swarm/host/resource_assembly.py) | 运行及兼容 · 装配发布版本的 Skill 和知识，保留旧工作区作用域及路径检查。 |
| [`search_contracts.py`](../../aidc_swarm/host/search_contracts.py) | 兼容保留 · 上游事件、回执、群/审批记录的类型和读取，供共享宿主及旧记录回归。站点通过案件出站队列发送。 |
| [`service.py`](../../aidc_swarm/host/service.py) | 运行路径 · 定义及发布员工、快照冻结、数据兼容和 Agent Core 的运行描述。 |
| [`session_scheduler.py`](../../aidc_swarm/host/session_scheduler.py) | 运行路径 · 持久化请求与会话、并发调度、执行生命周期。 |
| [`spec_provider.py`](../../aidc_swarm/host/spec_provider.py) | 运行路径 · 定义及发布员工、快照冻结、数据兼容和 Agent Core 的运行描述。 |
| [`sqlite_store.py`](../../aidc_swarm/host/sqlite_store.py) | 运行路径 · 定义及发布员工、快照冻结、数据兼容和 Agent Core 的运行描述。 |
| [`support/__init__.py`](../../aidc_swarm/host/support/__init__.py) | 包入口 · 保留对应 Python 包的初始化及上游模块导入。 |
| [`support/agents/__init__.py`](../../aidc_swarm/host/support/agents/__init__.py) | 包入口 · 保留对应 Python 包的初始化及上游模块导入。 |
| [`support/agents/harness/__init__.py`](../../aidc_swarm/host/support/agents/harness/__init__.py) | 包入口 · 保留对应 Python 包的初始化及上游模块导入。 |
| [`support/agents/harness/common/__init__.py`](../../aidc_swarm/host/support/agents/harness/common/__init__.py) | 包入口 · 保留对应 Python 包的初始化及上游模块导入。 |
| [`support/agents/harness/common/rails/__init__.py`](../../aidc_swarm/host/support/agents/harness/common/rails/__init__.py) | 包入口 · 保留对应 Python 包的初始化及上游模块导入。 |
| [`support/agents/harness/common/rails/ask_user_contract.py`](../../aidc_swarm/host/support/agents/harness/common/rails/ask_user_contract.py) | 权限边界 · 原生员工授权、工具分类、外部能力的校验和权限确认共用依赖，保留上游实现。 |
| [`support/agents/harness/common/rails/execution_guard/__init__.py`](../../aidc_swarm/host/support/agents/harness/common/rails/execution_guard/__init__.py) | 包入口 · 保留对应 Python 包的初始化及上游模块导入。 |
| [`support/agents/harness/common/rails/execution_guard/circuit_breaker_rail.py`](../../aidc_swarm/host/support/agents/harness/common/rails/execution_guard/circuit_breaker_rail.py) | 权限边界 · 原生员工授权、工具分类、外部能力的校验和权限确认共用依赖，保留上游实现。 |
| [`support/agents/harness/common/rails/permissions/__init__.py`](../../aidc_swarm/host/support/agents/harness/common/rails/permissions/__init__.py) | 包入口 · 保留对应 Python 包的初始化及上游模块导入。 |
| [`support/agents/harness/common/rails/permissions/_auto_permission/__init__.py`](../../aidc_swarm/host/support/agents/harness/common/rails/permissions/_auto_permission/__init__.py) | 包入口 · 保留对应 Python 包的初始化及上游模块导入。 |
| [`support/agents/harness/common/rails/permissions/_auto_permission/artifact_authorization.py`](../../aidc_swarm/host/support/agents/harness/common/rails/permissions/_auto_permission/artifact_authorization.py) | 兼容保留 · 上游自动审阅实现及其依赖。工单使用固定本案工具清单和人工审批，默认不会调用自动审阅。 |
| [`support/agents/harness/common/rails/permissions/_auto_permission/artifact_tracking_capture.py`](../../aidc_swarm/host/support/agents/harness/common/rails/permissions/_auto_permission/artifact_tracking_capture.py) | 兼容保留 · 上游自动审阅实现及其依赖。工单使用固定本案工具清单和人工审批，默认不会调用自动审阅。 |
| [`support/agents/harness/common/rails/permissions/_auto_permission/before_tool.py`](../../aidc_swarm/host/support/agents/harness/common/rails/permissions/_auto_permission/before_tool.py) | 兼容保留 · 上游自动审阅实现及其依赖。工单使用固定本案工具清单和人工审批，默认不会调用自动审阅。 |
| [`support/agents/harness/common/rails/permissions/_auto_permission/code_tool_bindings.py`](../../aidc_swarm/host/support/agents/harness/common/rails/permissions/_auto_permission/code_tool_bindings.py) | 兼容保留 · 上游自动审阅实现及其依赖。工单使用固定本案工具清单和人工审批，默认不会调用自动审阅。 |
| [`support/agents/harness/common/rails/permissions/_auto_permission/deny_response.py`](../../aidc_swarm/host/support/agents/harness/common/rails/permissions/_auto_permission/deny_response.py) | 兼容保留 · 上游自动审阅实现及其依赖。工单使用固定本案工具清单和人工审批，默认不会调用自动审阅。 |
| [`support/agents/harness/common/rails/permissions/_auto_permission/deterministic.py`](../../aidc_swarm/host/support/agents/harness/common/rails/permissions/_auto_permission/deterministic.py) | 兼容保留 · 上游自动审阅实现及其依赖。工单使用固定本案工具清单和人工审批，默认不会调用自动审阅。 |
| [`support/agents/harness/common/rails/permissions/_auto_permission/domain_grant_audit.py`](../../aidc_swarm/host/support/agents/harness/common/rails/permissions/_auto_permission/domain_grant_audit.py) | 兼容保留 · 上游自动审阅实现及其依赖。工单使用固定本案工具清单和人工审批，默认不会调用自动审阅。 |
| [`support/agents/harness/common/rails/permissions/_auto_permission/domain_manual.py`](../../aidc_swarm/host/support/agents/harness/common/rails/permissions/_auto_permission/domain_manual.py) | 兼容保留 · 上游自动审阅实现及其依赖。工单使用固定本案工具清单和人工审批，默认不会调用自动审阅。 |
| [`support/agents/harness/common/rails/permissions/_auto_permission/invocation_context.py`](../../aidc_swarm/host/support/agents/harness/common/rails/permissions/_auto_permission/invocation_context.py) | 兼容保留 · 上游自动审阅实现及其依赖。工单使用固定本案工具清单和人工审批，默认不会调用自动审阅。 |
| [`support/agents/harness/common/rails/permissions/_auto_permission/lifecycle.py`](../../aidc_swarm/host/support/agents/harness/common/rails/permissions/_auto_permission/lifecycle.py) | 兼容保留 · 上游自动审阅实现及其依赖。工单使用固定本案工具清单和人工审批，默认不会调用自动审阅。 |
| [`support/agents/harness/common/rails/permissions/_auto_permission/manual_authorization.py`](../../aidc_swarm/host/support/agents/harness/common/rails/permissions/_auto_permission/manual_authorization.py) | 兼容保留 · 上游自动审阅实现及其依赖。工单使用固定本案工具清单和人工审批，默认不会调用自动审阅。 |
| [`support/agents/harness/common/rails/permissions/_auto_permission/models.py`](../../aidc_swarm/host/support/agents/harness/common/rails/permissions/_auto_permission/models.py) | 兼容保留 · 上游自动审阅实现及其依赖。工单使用固定本案工具清单和人工审批，默认不会调用自动审阅。 |
| [`support/agents/harness/common/rails/permissions/_auto_permission/readonly_tool_bindings.py`](../../aidc_swarm/host/support/agents/harness/common/rails/permissions/_auto_permission/readonly_tool_bindings.py) | 兼容保留 · 上游自动审阅实现及其依赖。工单使用固定本案工具清单和人工审批，默认不会调用自动审阅。 |
| [`support/agents/harness/common/rails/permissions/_auto_permission/reviewer_audit.py`](../../aidc_swarm/host/support/agents/harness/common/rails/permissions/_auto_permission/reviewer_audit.py) | 兼容保留 · 上游自动审阅实现及其依赖。工单使用固定本案工具清单和人工审批，默认不会调用自动审阅。 |
| [`support/agents/harness/common/rails/permissions/_auto_permission/reviewer_execution.py`](../../aidc_swarm/host/support/agents/harness/common/rails/permissions/_auto_permission/reviewer_execution.py) | 兼容保留 · 上游自动审阅实现及其依赖。工单使用固定本案工具清单和人工审批，默认不会调用自动审阅。 |
| [`support/agents/harness/common/rails/permissions/_auto_permission/reviewer_metadata.py`](../../aidc_swarm/host/support/agents/harness/common/rails/permissions/_auto_permission/reviewer_metadata.py) | 兼容保留 · 上游自动审阅实现及其依赖。工单使用固定本案工具清单和人工审批，默认不会调用自动审阅。 |
| [`support/agents/harness/common/rails/permissions/_auto_permission/reviewer_override_consume.py`](../../aidc_swarm/host/support/agents/harness/common/rails/permissions/_auto_permission/reviewer_override_consume.py) | 兼容保留 · 上游自动审阅实现及其依赖。工单使用固定本案工具清单和人工审批，默认不会调用自动审阅。 |
| [`support/agents/harness/common/rails/permissions/_auto_permission/reviewer_override_gate.py`](../../aidc_swarm/host/support/agents/harness/common/rails/permissions/_auto_permission/reviewer_override_gate.py) | 兼容保留 · 上游自动审阅实现及其依赖。工单使用固定本案工具清单和人工审批，默认不会调用自动审阅。 |
| [`support/agents/harness/common/rails/permissions/_auto_permission/runtime_bridge.py`](../../aidc_swarm/host/support/agents/harness/common/rails/permissions/_auto_permission/runtime_bridge.py) | 兼容保留 · 上游自动审阅实现及其依赖。工单使用固定本案工具清单和人工审批，默认不会调用自动审阅。 |
| [`support/agents/harness/common/rails/permissions/_auto_permission/runtime_result.py`](../../aidc_swarm/host/support/agents/harness/common/rails/permissions/_auto_permission/runtime_result.py) | 兼容保留 · 上游自动审阅实现及其依赖。工单使用固定本案工具清单和人工审批，默认不会调用自动审阅。 |
| [`support/agents/harness/common/rails/permissions/artifact_path_provenance.py`](../../aidc_swarm/host/support/agents/harness/common/rails/permissions/artifact_path_provenance.py) | 权限边界 · 原生员工授权、工具分类、外部能力的校验和权限确认共用依赖，保留上游实现。 |
| [`support/agents/harness/common/rails/permissions/audit.py`](../../aidc_swarm/host/support/agents/harness/common/rails/permissions/audit.py) | 权限边界 · 原生员工授权、工具分类、外部能力的校验和权限确认共用依赖，保留上游实现。 |
| [`support/agents/harness/common/rails/permissions/auto_config.py`](../../aidc_swarm/host/support/agents/harness/common/rails/permissions/auto_config.py) | 权限边界 · 原生员工授权、工具分类、外部能力的校验和权限确认共用依赖，保留上游实现。 |
| [`support/agents/harness/common/rails/permissions/auto_decision.py`](../../aidc_swarm/host/support/agents/harness/common/rails/permissions/auto_decision.py) | 兼容保留 · 上游自动审阅实现及其依赖。工单使用固定本案工具清单和人工审批，默认不会调用自动审阅。 |
| [`support/agents/harness/common/rails/permissions/auto_permission_rail.py`](../../aidc_swarm/host/support/agents/harness/common/rails/permissions/auto_permission_rail.py) | 兼容保留 · 上游自动审阅实现及其依赖。工单使用固定本案工具清单和人工审批，默认不会调用自动审阅。 |
| [`support/agents/harness/common/rails/permissions/auto_reviewer.py`](../../aidc_swarm/host/support/agents/harness/common/rails/permissions/auto_reviewer.py) | 兼容保留 · 上游自动审阅实现及其依赖。工单使用固定本案工具清单和人工审批，默认不会调用自动审阅。 |
| [`support/agents/harness/common/rails/permissions/execution_provider_contract.py`](../../aidc_swarm/host/support/agents/harness/common/rails/permissions/execution_provider_contract.py) | 权限边界 · 原生员工授权、工具分类、外部能力的校验和权限确认共用依赖，保留上游实现。 |
| [`support/agents/harness/common/rails/permissions/generated_artifact_delivery.py`](../../aidc_swarm/host/support/agents/harness/common/rails/permissions/generated_artifact_delivery.py) | 权限边界 · 原生员工授权、工具分类、外部能力的校验和权限确认共用依赖，保留上游实现。 |
| [`support/agents/harness/common/rails/permissions/native_path_context.py`](../../aidc_swarm/host/support/agents/harness/common/rails/permissions/native_path_context.py) | 权限边界 · 原生员工授权、工具分类、外部能力的校验和权限确认共用依赖，保留上游实现。 |
| [`support/agents/harness/common/rails/permissions/network_scope.py`](../../aidc_swarm/host/support/agents/harness/common/rails/permissions/network_scope.py) | 权限边界 · 原生员工授权、工具分类、外部能力的校验和权限确认共用依赖，保留上游实现。 |
| [`support/agents/harness/common/rails/permissions/openjiuwen_contract.py`](../../aidc_swarm/host/support/agents/harness/common/rails/permissions/openjiuwen_contract.py) | 权限边界 · 原生员工授权、工具分类、外部能力的校验和权限确认共用依赖，保留上游实现。 |
| [`support/agents/harness/common/rails/permissions/permission_interrupt_rail.py`](../../aidc_swarm/host/support/agents/harness/common/rails/permissions/permission_interrupt_rail.py) | 权限边界 · 原生员工授权、工具分类、外部能力的校验和权限确认共用依赖，保留上游实现。 |
| [`support/agents/harness/common/rails/permissions/permissions_persist.py`](../../aidc_swarm/host/support/agents/harness/common/rails/permissions/permissions_persist.py) | 权限边界 · 原生员工授权、工具分类、外部能力的校验和权限确认共用依赖，保留上游实现。 |
| [`support/agents/harness/common/rails/permissions/persistent_audit.py`](../../aidc_swarm/host/support/agents/harness/common/rails/permissions/persistent_audit.py) | 权限边界 · 原生员工授权、工具分类、外部能力的校验和权限确认共用依赖，保留上游实现。 |
| [`support/agents/harness/common/rails/permissions/policy_eval.py`](../../aidc_swarm/host/support/agents/harness/common/rails/permissions/policy_eval.py) | 权限边界 · 原生员工授权、工具分类、外部能力的校验和权限确认共用依赖，保留上游实现。 |
| [`support/agents/harness/common/rails/permissions/protected_paths.py`](../../aidc_swarm/host/support/agents/harness/common/rails/permissions/protected_paths.py) | 权限边界 · 原生员工授权、工具分类、外部能力的校验和权限确认共用依赖，保留上游实现。 |
| [`support/agents/harness/common/rails/permissions/reviewer_redaction.py`](../../aidc_swarm/host/support/agents/harness/common/rails/permissions/reviewer_redaction.py) | 兼容保留 · 上游自动审阅实现及其依赖。工单使用固定本案工具清单和人工审批，默认不会调用自动审阅。 |
| [`support/agents/harness/common/rails/permissions/reviewer_route.py`](../../aidc_swarm/host/support/agents/harness/common/rails/permissions/reviewer_route.py) | 兼容保留 · 上游自动审阅实现及其依赖。工单使用固定本案工具清单和人工审批，默认不会调用自动审阅。 |
| [`support/agents/harness/common/rails/permissions/reviewer_stream_metadata.py`](../../aidc_swarm/host/support/agents/harness/common/rails/permissions/reviewer_stream_metadata.py) | 兼容保留 · 上游自动审阅实现及其依赖。工单使用固定本案工具清单和人工审批，默认不会调用自动审阅。 |
| [`support/agents/harness/common/rails/permissions/root_ask_user.py`](../../aidc_swarm/host/support/agents/harness/common/rails/permissions/root_ask_user.py) | 权限边界 · 原生员工授权、工具分类、外部能力的校验和权限确认共用依赖，保留上游实现。 |
| [`support/agents/harness/common/rails/permissions/root_context.py`](../../aidc_swarm/host/support/agents/harness/common/rails/permissions/root_context.py) | 权限边界 · 原生员工授权、工具分类、外部能力的校验和权限确认共用依赖，保留上游实现。 |
| [`support/agents/harness/common/rails/permissions/root_context_rail.py`](../../aidc_swarm/host/support/agents/harness/common/rails/permissions/root_context_rail.py) | 权限边界 · 原生员工授权、工具分类、外部能力的校验和权限确认共用依赖，保留上游实现。 |
| [`support/agents/harness/common/rails/permissions/root_permission_queue.py`](../../aidc_swarm/host/support/agents/harness/common/rails/permissions/root_permission_queue.py) | 权限边界 · 原生员工授权、工具分类、外部能力的校验和权限确认共用依赖，保留上游实现。 |
| [`support/agents/harness/common/rails/permissions/root_permission_queue_rail.py`](../../aidc_swarm/host/support/agents/harness/common/rails/permissions/root_permission_queue_rail.py) | 权限边界 · 原生员工授权、工具分类、外部能力的校验和权限确认共用依赖，保留上游实现。 |
| [`support/agents/harness/common/rails/permissions/sandbox_profile.py`](../../aidc_swarm/host/support/agents/harness/common/rails/permissions/sandbox_profile.py) | 权限边界 · 原生员工授权、工具分类、外部能力的校验和权限确认共用依赖，保留上游实现。 |
| [`support/agents/harness/common/rails/permissions/send_file_path_guard.py`](../../aidc_swarm/host/support/agents/harness/common/rails/permissions/send_file_path_guard.py) | 权限边界 · 原生员工授权、工具分类、外部能力的校验和权限确认共用依赖，保留上游实现。 |
| [`support/agents/harness/common/rails/permissions/tool_binding.py`](../../aidc_swarm/host/support/agents/harness/common/rails/permissions/tool_binding.py) | 权限边界 · 原生员工授权、工具分类、外部能力的校验和权限确认共用依赖，保留上游实现。 |
| [`support/agents/harness/common/rails/permissions/tool_capabilities.py`](../../aidc_swarm/host/support/agents/harness/common/rails/permissions/tool_capabilities.py) | 权限边界 · 原生员工授权、工具分类、外部能力的校验和权限确认共用依赖，保留上游实现。 |
| [`support/agents/harness/common/rails/permissions/tool_decision_facts.py`](../../aidc_swarm/host/support/agents/harness/common/rails/permissions/tool_decision_facts.py) | 权限边界 · 原生员工授权、工具分类、外部能力的校验和权限确认共用依赖，保留上游实现。 |
| [`support/agents/harness/common/rails/permissions/tool_invocation_key.py`](../../aidc_swarm/host/support/agents/harness/common/rails/permissions/tool_invocation_key.py) | 权限边界 · 原生员工授权、工具分类、外部能力的校验和权限确认共用依赖，保留上游实现。 |
| [`support/agents/harness/common/rails/permissions/tool_permission_context.py`](../../aidc_swarm/host/support/agents/harness/common/rails/permissions/tool_permission_context.py) | 权限边界 · 原生员工授权、工具分类、外部能力的校验和权限确认共用依赖，保留上游实现。 |
| [`support/agents/harness/common/rails/permissions/trusted_search_urls.py`](../../aidc_swarm/host/support/agents/harness/common/rails/permissions/trusted_search_urls.py) | 权限边界 · 原生员工授权、工具分类、外部能力的校验和权限确认共用依赖，保留上游实现。 |
| [`support/agents/harness/common/rails/permissions/url_safety.py`](../../aidc_swarm/host/support/agents/harness/common/rails/permissions/url_safety.py) | 权限边界 · 原生员工授权、工具分类、外部能力的校验和权限确认共用依赖，保留上游实现。 |
| [`support/agents/harness/common/tools/__init__.py`](../../aidc_swarm/host/support/agents/harness/common/tools/__init__.py) | 包入口 · 保留对应 Python 包的初始化及上游模块导入。 |
| [`support/agents/harness/common/tools/command_runtime.py`](../../aidc_swarm/host/support/agents/harness/common/tools/command_runtime.py) | 兼容保留 · 上游权限规则共享的工具标识、参数及路径辅助代码。AIDC 的运行时能力清单不提供这些通用工具。 |
| [`support/agents/harness/common/tools/pdf_tools.py`](../../aidc_swarm/host/support/agents/harness/common/tools/pdf_tools.py) | 兼容保留 · 上游权限规则共享的工具标识、参数及路径辅助代码。AIDC 的运行时能力清单不提供这些通用工具。 |
| [`support/agents/harness/common/tools/search_tools.py`](../../aidc_swarm/host/support/agents/harness/common/tools/search_tools.py) | 兼容保留 · 上游权限规则共享的工具标识、参数及路径辅助代码。AIDC 的运行时能力清单不提供这些通用工具。 |
| [`support/agents/harness/common/workspace_paths.py`](../../aidc_swarm/host/support/agents/harness/common/workspace_paths.py) | 兼容保留 · 上游权限规则共享的工具标识、参数及路径辅助代码。AIDC 的运行时能力清单不提供这些通用工具。 |
| [`support/common/__init__.py`](../../aidc_swarm/host/support/common/__init__.py) | 包入口 · 保留对应 Python 包的初始化及上游模块导入。 |
| [`support/common/config.py`](../../aidc_swarm/host/support/common/config.py) | 运行及兼容 · 站点路径、租户、运行身份和上游共享配置的辅助类型。 |
| [`support/common/context_window.py`](../../aidc_swarm/host/support/common/context_window.py) | 运行路径 · 模型发布、上下文预算、推理参数和流式工具调用兼容。 |
| [`support/common/file_download_token.py`](../../aidc_swarm/host/support/common/file_download_token.py) | 兼容保留 · 上游宿主历史文件视图的下载标识。AIDC 的工单附件由产品授权下载。 |
| [`support/common/llm_provider_compat_patch.py`](../../aidc_swarm/host/support/common/llm_provider_compat_patch.py) | 运行路径 · 模型发布、上下文预算、推理参数和流式工具调用兼容。 |
| [`support/common/mcp_config.py`](../../aidc_swarm/host/support/common/mcp_config.py) | 兼容保留 · 上游资源目录接口的通用接线。AIDC 不通过宿主安装或向员工开放通用 MCP，现场工具由工单注入。 |
| [`support/common/model_config_validation.py`](../../aidc_swarm/host/support/common/model_config_validation.py) | 运行路径 · 模型发布、上下文预算、推理参数和流式工具调用兼容。 |
| [`support/common/permission_mode.py`](../../aidc_swarm/host/support/common/permission_mode.py) | 权限边界 · 解析旧策略和工具分类，保护工具和路径授权。 |
| [`support/common/permission_tools.py`](../../aidc_swarm/host/support/common/permission_tools.py) | 权限边界 · 解析旧策略和工具分类，保护工具和路径授权。 |
| [`support/common/reasoning_config.py`](../../aidc_swarm/host/support/common/reasoning_config.py) | 运行路径 · 模型发布、上下文预算、推理参数和流式工具调用兼容。 |
| [`support/common/reasoning_injector.py`](../../aidc_swarm/host/support/common/reasoning_injector.py) | 运行路径 · 模型发布、上下文预算、推理参数和流式工具调用兼容。 |
| [`support/common/tool_display.py`](../../aidc_swarm/host/support/common/tool_display.py) | 权限边界 · 解析旧策略和工具分类，保护工具和路径授权。 |
| [`support/common/utils.py`](../../aidc_swarm/host/support/common/utils.py) | 运行及兼容 · 站点路径、租户、运行身份和上游共享配置的辅助类型。 |
| [`support/enterprise/__init__.py`](../../aidc_swarm/host/support/enterprise/__init__.py) | 包入口 · 保留对应 Python 包的初始化及上游模块导入。 |
| [`support/enterprise/edition.py`](../../aidc_swarm/host/support/enterprise/edition.py) | 运行及兼容 · 站点路径、租户、运行身份和上游共享配置的辅助类型。 |
| [`support/enterprise/tenant/__init__.py`](../../aidc_swarm/host/support/enterprise/tenant/__init__.py) | 包入口 · 保留对应 Python 包的初始化及上游模块导入。 |
| [`support/enterprise/tenant/tenant_paths.py`](../../aidc_swarm/host/support/enterprise/tenant/tenant_paths.py) | 运行及兼容 · 站点路径、租户、运行身份和上游共享配置的辅助类型。 |
| [`support/runtime/__init__.py`](../../aidc_swarm/host/support/runtime/__init__.py) | 包入口 · 保留对应 Python 包的初始化及上游模块导入。 |
| [`support/runtime/model_catalog.py`](../../aidc_swarm/host/support/runtime/model_catalog.py) | 运行路径 · 模型发布、上下文预算、推理参数和流式工具调用兼容。 |
| [`support/runtime/run_context.py`](../../aidc_swarm/host/support/runtime/run_context.py) | 运行及兼容 · 站点路径、租户、运行身份和上游共享配置的辅助类型。 |
| [`support/runtime/run_permissions.py`](../../aidc_swarm/host/support/runtime/run_permissions.py) | 权限边界 · 解析旧策略和工具分类，保护工具和路径授权。 |
| [`support/server/__init__.py`](../../aidc_swarm/host/support/server/__init__.py) | 包入口 · 保留对应 Python 包的初始化及上游模块导入。 |
| [`support/server/runtime/__init__.py`](../../aidc_swarm/host/support/server/runtime/__init__.py) | 包入口 · 保留对应 Python 包的初始化及上游模块导入。 |
| [`support/server/runtime/sandbox_no_host_fallback.py`](../../aidc_swarm/host/support/server/runtime/sandbox_no_host_fallback.py) | 权限边界 · 解析旧策略和工具分类，保护工具和路径授权。 |
| [`support/server/runtime/tokenizer_service.py`](../../aidc_swarm/host/support/server/runtime/tokenizer_service.py) | 运行路径 · 模型发布、上下文预算、推理参数和流式工具调用兼容。 |
| [`web_conversations.py`](../../aidc_swarm/host/web_conversations.py) | 兼容保留 · 上游事件、回执、群/审批记录的类型和读取，供共享宿主及旧记录回归。站点通过案件出站队列发送。 |
