# WorkSwarm 员工宿主测试盘点

来源为 [WorkSwarm 453dce3](https://github.com/openJiuwen-ai/jiuwenswarm/tree/453dce3054babf7f3a7000c8e57e068de01d8d2e)。按原仓 `tests/` 下路径包含 `jiuwenmate` 的 Python 文件盘点，一共 86 个。适用用例保留上游文件名和断言目标，迁入 [默认 pytest 目录](../../tests/unit/host_upstream/)。参数化后的用例数由 pytest 收集。下表按 Python 测试函数计数。

全迁 14 个文件，部分迁入 6 个文件，排除 66 个文件。共迁入 298 个原始测试函数。

上游路径前缀：**集成** = `tests/integration_tests/jiuwenmate/`，**宿主** = `tests/unit_tests/server/jiuwenmate/`，**渠道** = `tests/unit_tests/channel/`。表内省略 `.py`。

## 迁入与排除

| 上游文件 | 处理及测试函数数 | 依据 |
| --- | --- | --- |
| 集成 · `test_bash_feishu_cli_real_core` | 排除 3 | 运维 Agent 不在宿主执行命令。命令须经过案件审批和 ADX 沙箱。 |
| 集成 · `test_cached_artifact_real_core` | 排除 1 | 上游群附件、聊天搜索、群目录或群协作，未接入案件派工。 |
| 集成 · `test_cross_group_search_real_core` | 排除 1 | 上游群附件、聊天搜索、群目录或群协作，未接入案件派工。 |
| 集成 · `test_group_directory_real_core` | 排除 1 | 上游群附件、聊天搜索、群目录或群协作，未接入案件派工。 |
| 集成 · `test_group_records_real_core` | 排除 1 | 上游群附件、聊天搜索、群目录或群协作，未接入案件派工。 |
| 集成 · `test_group_sharing_real_core` | 排除 3 | 上游群附件、聊天搜索、群目录或群协作，未接入案件派工。 |
| 集成 · `test_web_disconnect` | 排除 2 | 上游私人聊天 Web/WS 入口。AIDC 会话通过案件 API，真实模型链路见 test_live_dispatch，浏览器见 check_case_conversation。 |
| 集成 · `test_web_real_core` | 排除 9 | 上游私人聊天 Web/WS 入口。AIDC 会话通过案件 API，真实模型链路见 test_live_dispatch，浏览器见 check_case_conversation。 |
| 渠道 · `test_web_channel_jiuwenmate_stream` | 排除 1 | 上游私人聊天 Web/WS 入口。AIDC 会话通过案件 API，真实模型链路见 test_live_dispatch，浏览器见 check_case_conversation。 |
| 宿主 · `test_agent_mail_local_provider` | 排除 14 | 上游个人员工邮箱和本地邮件工具。AIDC 值班通知走渠道出站队列。 |
| 宿主 · `test_agent_mail_runtime` | 排除 13 | 上游个人员工邮箱和本地邮件工具。AIDC 值班通知走渠道出站队列。 |
| 宿主 · [`test_approval_runtime_ownership`](../../tests/unit/host_upstream/test_approval_runtime_ownership.py) | 部分迁入 1/2 | 保留每个运行实例独占审批通道的测试。排除 WorkSwarm 的 Web 单例工厂。 |
| 宿主 · `test_bash_runtime` | 排除 18 | 运维 Agent 不在宿主执行命令。命令须经过案件审批和 ADX 沙箱。 |
| 宿主 · [`test_budget_port`](../../tests/unit/host_upstream/test_budget_port.py) | 全迁 15 | 预算的原子预留、结算、取消和重启补记。 |
| 宿主 · `test_channel_records` | 排除 9 | 验证上游个人员工连接和 Web/IM 会话接线。AIDC 通过站点的成员绑定及渠道 API，见 test_channel_outbox 和 check_channel_recovery。 |
| 宿主 · [`test_chat_read_transactions`](../../tests/unit/host_upstream/test_chat_read_transactions.py) | 全迁 7 | SQLite 只读事务与历史查询，检查读取不会竞争写锁。 |
| 宿主 · `test_cli_capability_publication` | 排除 7 | 运维 Agent 不在宿主执行命令。命令须经过案件审批和 ADX 沙箱。 |
| 宿主 · `test_cli_group_read` | 排除 23 | 上游群附件、聊天搜索、群目录或群协作，未接入案件派工。 |
| 宿主 · `test_cli_group_real_payload` | 排除 4 | 上游群附件、聊天搜索、群目录或群协作，未接入案件派工。 |
| 宿主 · `test_colleague_connections` | 排除 43 | 验证上游个人员工连接和 Web/IM 会话接线。AIDC 通过站点的成员绑定及渠道 API，见 test_channel_outbox 和 check_channel_recovery。 |
| 宿主 · [`test_commit_port`](../../tests/unit/host_upstream/test_commit_port.py) | 全迁 40 | 执行事件持久化、顺序、幂等、权限暂停和附件元数据。 |
| 宿主 · `test_confirmed_delivery_archive` | 排除 6 | 上游跨群内容共享及审批。AIDC 以工单和现场来源控制权限，见 test_case_rights、test_operator_review 和 check_case_attachment。 |
| 宿主 · [`test_core_contract`](../../tests/unit/host_upstream/test_core_contract.py) | 全迁 20 | Agent Core 单次执行契约，覆盖身份、版本、作用域和上下文预算。 |
| 宿主 · `test_cross_group_search` | 排除 23 | 上游群附件、聊天搜索、群目录或群协作，未接入案件派工。 |
| 宿主 · `test_delivery_sharing_redaction` | 排除 9 | 上游跨群内容共享及审批。AIDC 以工单和现场来源控制权限，见 test_case_rights、test_operator_review 和 check_case_attachment。 |
| 宿主 · [`test_delivery_shutdown`](../../tests/unit/host_upstream/test_delivery_shutdown.py) | 全迁 1 | 有投递任务运行时停机，未完成记录可继续处理。 |
| 宿主 · `test_dingtalk_cli_app_scope` | 排除 2 | 上游员工内置钉钉 CLI 或群入口，不是 AIDC 渠道网关的执行路径。 |
| 宿主 · `test_dingtalk_cli_encoding` | 排除 4 | 上游员工内置钉钉 CLI 或群入口，不是 AIDC 渠道网关的执行路径。 |
| 宿主 · `test_dingtalk_cli_local_provider` | 排除 90 | 上游员工内置钉钉 CLI 或群入口，不是 AIDC 渠道网关的执行路径。 |
| 宿主 · `test_dingtalk_cli_tool` | 排除 31 | 上游员工内置钉钉 CLI 或群入口，不是 AIDC 渠道网关的执行路径。 |
| 宿主 · `test_dingtalk_group_events` | 排除 14 | 上游员工内置钉钉 CLI 或群入口，不是 AIDC 渠道网关的执行路径。 |
| 宿主 · `test_dingtalk_group_membership_inspection` | 排除 3 | 上游员工内置钉钉 CLI 或群入口，不是 AIDC 渠道网关的执行路径。 |
| 宿主 · `test_dingtalk_group_membership_polling` | 排除 9 | 上游员工内置钉钉 CLI 或群入口，不是 AIDC 渠道网关的执行路径。 |
| 宿主 · `test_dingtalk_group_polling` | 排除 44 | 上游员工内置钉钉 CLI 或群入口，不是 AIDC 渠道网关的执行路径。 |
| 宿主 · `test_dingtalk_group_runtime` | 排除 13 | 上游员工内置钉钉 CLI 或群入口，不是 AIDC 渠道网关的执行路径。 |
| 宿主 · `test_dingtalk_production_wiring` | 排除 52 | 上游员工内置钉钉 CLI 或群入口，不是 AIDC 渠道网关的执行路径。 |
| 宿主 · [`test_dropped_stream_retry`](../../tests/unit/host_upstream/test_dropped_stream_retry.py) | 全迁 7 | 保留流式响应中断后的重试行为，避免重试重复交付。 |
| 宿主 · [`test_employee_permission_runtime`](../../tests/unit/host_upstream/test_employee_permission_runtime.py) | 全迁 4 | 确认回调与员工权限策略的运行时边界。 |
| 宿主 · [`test_execution_control_service`](../../tests/unit/host_upstream/test_execution_control_service.py) | 全迁 10 | 停止、取消、继续和冲突控制。 |
| 宿主 · [`test_execution_failure_notices`](../../tests/unit/host_upstream/test_execution_failure_notices.py) | 全迁 19 | 执行失败后的状态、回执和重试语义。去掉宿主 Shell 后，把原清理异常测试改为预算清理失败，验证请求仍结束，日志不泄露异常原文。 |
| 宿主 · `test_feishu_cli_production_wiring` | 排除 10 | 上游飞书 CLI 安装、环境准备与工具，AIDC 通过独立渠道网关配置渠道。 |
| 宿主 · `test_feishu_group_production_wiring` | 排除 44 | 上游员工的飞书群接入、群注册及消息扇出。 |
| 宿主 · `test_group_approval_reliability` | 排除 21 | 上游跨群内容共享及审批。AIDC 以工单和现场来源控制权限，见 test_case_rights、test_operator_review 和 check_case_attachment。 |
| 宿主 · `test_group_chat_port` | 排除 27 | 上游群附件、聊天搜索、群目录或群协作，未接入案件派工。 |
| 宿主 · `test_group_collaboration` | 排除 9 | 上游群附件、聊天搜索、群目录或群协作，未接入案件派工。 |
| 宿主 · `test_group_content_reuse` | 排除 16 | 上游群附件、聊天搜索、群目录或群协作，未接入案件派工。 |
| 宿主 · `test_group_directory_attachment` | 排除 18 | 上游群附件、聊天搜索、群目录或群协作，未接入案件派工。 |
| 宿主 · `test_group_search_platform_ids` | 排除 4 | 上游群附件、聊天搜索、群目录或群协作，未接入案件派工。 |
| 宿主 · `test_group_share_repository` | 排除 33 | 上游跨群内容共享及审批。AIDC 以工单和现场来源控制权限，见 test_case_rights、test_operator_review 和 check_case_attachment。 |
| 宿主 · `test_group_sharing_gateway` | 排除 1 | 上游跨群内容共享及审批。AIDC 以工单和现场来源控制权限，见 test_case_rights、test_operator_review 和 check_case_attachment。 |
| 宿主 · `test_group_sharing_owner_flow` | 排除 14 | 上游跨群内容共享及审批。AIDC 以工单和现场来源控制权限，见 test_case_rights、test_operator_review 和 check_case_attachment。 |
| 宿主 · `test_group_sharing_service` | 排除 21 | 上游跨群内容共享及审批。AIDC 以工单和现场来源控制权限，见 test_case_rights、test_operator_review 和 check_case_attachment。 |
| 宿主 · `test_handoff_permission_origins` | 排除 4 | 上游 IM 执行确认及转交入口未接入。保留共享审批记录的兼容测试和 AIDC 审批复验。 |
| 宿主 · `test_handoff_tool_approvals` | 排除 5 | 上游 IM 执行确认及转交入口未接入。保留共享审批记录的兼容测试和 AIDC 审批复验。 |
| 宿主 · `test_im_permission_replies` | 排除 20 | 上游 IM 执行确认及转交入口未接入。保留共享审批记录的兼容测试和 AIDC 审批复验。 |
| 宿主 · `test_lark_cli_runtime` | 排除 14 | 上游飞书 CLI 安装、环境准备与工具，AIDC 通过独立渠道网关配置渠道。 |
| 宿主 · `test_management_query` | 排除 12 | 上游员工管理查询和批量活动统计。AIDC 状态来自案件与员工 API。 |
| 宿主 · `test_message_driven_group_registration` | 排除 12 | 上游员工的飞书群接入、群注册及消息扇出。 |
| 宿主 · `test_model_refresh` | 排除 8 | 上游 Gateway/WS 模型设置的入口。保留模型刷新宿主回归，AIDC 界面保存与探测由 check_settings_workflow 验证。 |
| 宿主 · [`test_output_files`](../../tests/unit/host_upstream/test_output_files.py) | 部分迁入 5/21 | 保留输出路径、内容变化、哈希和失效链接校验。排除旧 Web 下载签名和 IM 附件转发。 |
| 宿主 · `test_owner_web_group_read` | 排除 11 | 上游群附件、聊天搜索、群目录或群协作，未接入案件派工。 |
| 宿主 · [`test_permission_approval_recovery`](../../tests/unit/host_upstream/test_permission_approval_recovery.py) | 全迁 9 | 审批暂停后重启，从持久记录恢复，以及幂等恢复。 |
| 宿主 · [`test_permission_approvals`](../../tests/unit/host_upstream/test_permission_approvals.py) | 全迁 3 | 挂起、决策和恢复所依赖的审批记录。 |
| 宿主 · [`test_persistent_agent_service`](../../tests/unit/host_upstream/test_persistent_agent_service.py) | 全迁 57 | 员工发布、草稿、模型更新、旧版本指纹、清理和资源快照。按 AIDC 发布配置更新断言。 |
| 宿主 · `test_persistent_shell_environment` | 排除 3 | 运维 Agent 不在宿主执行命令。命令须经过案件审批和 ADX 沙箱。 |
| 宿主 · `test_presentation_package` | 排除 4 | 上游演示文稿和办公室文件工具的全局补丁。AIDC 员工附件通过案件文件工具交付。 |
| 宿主 · [`test_recovery_service`](../../tests/unit/host_upstream/test_recovery_service.py) | 全迁 11 | 正在运行或已排队的请求在重启时如何收敛。 |
| 宿主 · [`test_request_routing`](../../tests/unit/host_upstream/test_request_routing.py) | 部分迁入 12/16 | 保留共享请求队列的租户、幂等和路由约束。排除上游聊天入口与群会话编排用例。 |
| 宿主 · [`test_resource_assembly`](../../tests/unit/host_upstream/test_resource_assembly.py) | 部分迁入 12/17 | 保留 Skill 与知识冻结及资源路径约束。排除应用市场和海量办公室工具的发布用例。 |
| 宿主 · [`test_resource_scope`](../../tests/unit/host_upstream/test_resource_scope.py) | 部分迁入 22/25 | 保留工作区路径验证、旧快照的显式作用域契约和安全发布；排除飞书、全权限模式和旧办公室提示升级。员工草稿保护由发布测试覆盖。 |
| 宿主 · `test_scheduled_requests` | 排除 14 | 上游个人定时执行入口关闭。AIDC 排班、升级、超时及主动通知由 test_duty_cycle 和 check_duty_recovery 覆盖。 |
| 宿主 · `test_session_artifact_sharing` | 排除 4 | 上游跨群内容共享及审批。AIDC 以工单和现场来源控制权限，见 test_case_rights、test_operator_review 和 check_case_attachment。 |
| 宿主 · [`test_session_scheduler`](../../tests/unit/host_upstream/test_session_scheduler.py) | 部分迁入 29/35 | 保留同会话串行、跨员工并发、暂停恢复、稿件归属和退出。排除旧群消息取证和办公室交付提示。 |
| 宿主 · `test_sharing_cache_revocation` | 排除 21 | 上游跨群内容共享及审批。AIDC 以工单和现场来源控制权限，见 test_case_rights、test_operator_review 和 check_case_attachment。 |
| 宿主 · `test_split_gateway_contract` | 排除 1 | 上游网关与员工私聊服务之间的专有通信协议，AIDC 网关通过站点 API。 |
| 宿主 · `test_thinking_notice` | 排除 6 | 上游 IM 的思考中状态推送；AIDC 界面使用案件事件。 |
| 宿主 · `test_three_channel_shared_agent` | 排除 4 | 验证上游个人员工连接和 Web/IM 会话接线。AIDC 通过站点的成员绑定及渠道 API，见 test_channel_outbox 和 check_channel_recovery。 |
| 宿主 · `test_web_adapter` | 排除 28 | 上游私人聊天 Web/WS 入口。AIDC 会话通过案件 API，真实模型链路见 test_live_dispatch，浏览器见 check_case_conversation。 |
| 宿主 · `test_web_private_chat` | 排除 32 | 上游私人聊天 Web/WS 入口。AIDC 会话通过案件 API，真实模型链路见 test_live_dispatch，浏览器见 check_case_conversation。 |
| 宿主 · `test_welink_approval_notices` | 排除 4 | 上游 WeLink 入口、附件和办公室工具。AIDC 的独立渠道网关与案件附件流程另有回归。 |
| 宿主 · `test_welink_media` | 排除 6 | 上游 WeLink 入口、附件和办公室工具。AIDC 的独立渠道网关与案件附件流程另有回归。 |
| 宿主 · `test_welink_multi_inbound` | 排除 12 | 上游 WeLink 入口、附件和办公室工具。AIDC 的独立渠道网关与案件附件流程另有回归。 |
| 宿主 · `test_welink_office_settings` | 排除 3 | 上游 WeLink 入口、附件和办公室工具。AIDC 的独立渠道网关与案件附件流程另有回归。 |
| 宿主 · `test_welink_office_tool` | 排除 12 | 上游 WeLink 入口、附件和办公室工具。AIDC 的独立渠道网关与案件附件流程另有回归。 |
| 宿主 · [`test_window_backend`](../../tests/unit/host_upstream/test_window_backend.py) | 全迁 14 | 持久会话窗口、重试和跨会话隔离。 |
| 宿主 · `test_workspace_relative_tools` | 排除 6 | 上游演示文稿和办公室文件工具的全局补丁。AIDC 员工附件通过案件文件工具交付。 |

## 部分迁入文件中排除的函数

| 文件 | 原始测试函数 |
| --- | --- |
| `test_approval_runtime_ownership.py` | `test_production_web_factory_claims_only_web_approvals` |
| `test_output_files.py` | `test_channel_manager_passes_dingtalk_group_upload_context` |
| `test_output_files.py` | `test_channel_manager_reads_the_agent_output_directly_and_rejects_changed_content` |
| `test_output_files.py` | `test_delivery_service_wakes_on_paused_and_keeps_the_uploaded_file_key` |
| `test_output_files.py` | `test_dingtalk_group_upload_carries_trusted_sender_and_share_mode` |
| `test_output_files.py` | `test_feishu_file_result_sends_caption_then_uploads_once_and_reports_file_key` |
| `test_output_files.py` | `test_feishu_file_retry_reuses_the_uploaded_file_key` |
| `test_output_files.py` | `test_feishu_file_retry_with_uploaded_key_does_not_need_workspace_file` |
| `test_output_files.py` | `test_feishu_image_retry_reuses_key_without_workspace_file` |
| `test_output_files.py` | `test_feishu_image_upload_failure_does_not_send_another_file` |
| `test_output_files.py` | `test_feishu_qr_result_is_an_inline_image_with_caption` |
| `test_output_files.py` | `test_final_uses_the_verified_workspace_file_and_makes_it_available_on_web` |
| `test_output_files.py` | `test_owner_artifacts_exclude_links_and_missing_workspaces` |
| `test_output_files.py` | `test_owner_artifacts_include_existing_outputs_from_all_employee_sessions` |
| `test_output_files.py` | `test_paused_hands_off_files_and_feishu_claims_the_shared_workspace_output` |
| `test_output_files.py` | `test_shared_workspace_output_is_not_copied_into_a_second_persistent_directory` |
| `test_output_files.py` | `test_web_file_view_signs_the_agent_output_without_copying_it` |
| `test_request_routing.py` | `test_one_group_is_shared_while_each_colleague_has_its_own_session` |
| `test_request_routing.py` | `test_same_colleague_in_same_group_reuses_one_session` |
| `test_request_routing.py` | `test_same_platform_chat_in_different_namespaces_is_isolated` |
| `test_request_routing.py` | `test_web_and_im_private_chats_are_separate_sessions` |
| `test_resource_assembly.py` | `test_a_plugin_without_skills_publishes_its_tools_and_rails` |
| `test_resource_assembly.py` | `test_installed_catalog_reads_a_plugin_from_the_skill_library` |
| `test_resource_assembly.py` | `test_installed_catalog_reads_a_skill_shipped_with_an_expert` |
| `test_resource_assembly.py` | `test_installed_catalog_reads_skills_bundled_in_a_plugin_package` |
| `test_resource_assembly.py` | `test_installed_catalog_resolves_a_hub_asset_id_to_its_package` |
| `test_resource_scope.py` | `test_feishu_direct_message_can_read_only_the_published_knowledge_copy` |
| `test_resource_scope.py` | `test_full_access_opens_host_paths_only_for_that_published_profile` |
| `test_resource_scope.py` | `test_refresh_republishes_only_colleagues_without_pending_edits` |
| `test_session_scheduler.py` | `test_direct_message_gets_search_port_without_group_trigger_preflight` |
| `test_session_scheduler.py` | `test_group_collaboration_roster_contains_only_published_active_members_of_that_group` |
| `test_session_scheduler.py` | `test_group_execution_preserves_verified_bot_mention_after_trigger_refresh` |
| `test_session_scheduler.py` | `test_group_message_keeps_current_trigger_preflight_and_search_port` |
| `test_session_scheduler.py` | `test_invocation_guides_session_drafts_and_shared_final_output` |
| `test_session_scheduler.py` | `test_scheduled_execution_does_not_get_group_search_port` |
