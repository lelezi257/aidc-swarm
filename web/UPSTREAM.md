# WorkSwarm Web 基座

来源为 [WorkSwarm 前端](https://github.com/openJiuwen-ai/jiuwenswarm/tree/453dce3054babf7f3a7000c8e57e068de01d8d2e/jiuwenswarm/channels/web/frontend/src)，Apache-2.0。这里的 upstream 目录保留对应的上游相对路径、版权声明和主题。升级时逐个比对。

| 用户操作 | 复用的源码 | 本产品的接入 |
| --- | --- | --- |
| 进入工作台、发起任务、切换应用 | components/SessionSidebar | 导航注册 AIDC 首页、队列、现场、团队、经验与设置。企业空间入口替换为本站已认证成员和退出。 |
| 在设置中选模块和切换表单 | features/settings/SettingsPageLayout、SettingsServicesProvider、SettingsSection、确认弹窗和变更登记 | 注册模型、消息渠道和站点配置。身份及保存结果来自 AIDC 的 HTTP 服务。 |
| 配置模型、验证、返回修改或继续存草稿 | modules/models/ModelDialog、ModelNameField、ModelProviderSelect、modelValidation、components/form | 对接本站允许的 OpenAI 兼容端点；账号 OAuth、Anthropic 和运行时未使用的调参项从可选操作收起。编辑生成新版本。启用需独立的服务端工具回执，历史员工版本继续引用原连接。 |
| 配置个人及企业微信 | modules/channels/forms/StandardChannelForm、原生表单状态及密码控件 | 用户可扫描网关的二维码、更新企业机器人凭据、绑定成员和查看适配器心跳。上游此版可视目录列出小艺、飞书、钉钉、Telegram、Discord、Slack。它们各有自己的运行协议，当前 AIDC 投递链验收范围为个人微信和企业微信。 |
| 跟进工单 | src 下的 AIDC 页面 | 值班首页、持续对话、权限、派工、证据与报告。 |

这些页面在同一 Web 入口和登录会话中运行。前端禁止缓存服务端密钥。渠道保存回执、网关就绪、外部用户收到消息是三种独立的状态。

## 使用原生渠道设置服务

站点登记自己的 WorkSwarm WebSocket 网关以后，「消息渠道」同时挂载上游原版 ChannelsModule。飞书、钉钉、小艺、Telegram、Discord 和 Slack 的列表、账号表单、启停和解绑走原生配置接口。服务器只允许该站点的渠道设置方法，将密钥遮挡后再交给浏览器；未改动的密钥在服务端按原账号合并，写入前检查配置版本。管理这些渠道与“该渠道的一条私聊已被 AIDC 归案并回送”须分别验证。

部署配置 `AIDC_CHANNEL_GATEWAYS_FILE` 指向由运维维护的 JSON，例如：

```json
{"west":{"url":"wss://private-gateway.example/ws","token_env":"WEST_CHANNEL_GATEWAY_TOKEN"}}
```

只连接本站拥有管理权的专属网关。无鉴权的网关限私有隔离网络使用。AIDC 的微信入案、HyperAgent 和设置首页可独立运行，无需启动另一份 WorkSwarm 产品。
