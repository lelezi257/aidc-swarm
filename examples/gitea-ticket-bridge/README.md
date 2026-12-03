# Gitea 工单桥接示例

单独部署此桥接进程，每个实例固定一个仓库。使用 Gitea 的仓库 Webhook 将 `issues` 和 `issue_comment` 事件送到 `/gitea`。桥接校验 Gitea 的签名，将新工单或新评论提交到 AIDC。AIDC 根据本站配置将处理阶段送到 `/status`，桥接将状态写回原 issue。重复投递同一状态时检查已写的事件编号。

配置 `GITEA_URL`、`GITEA_REPOSITORY`、`GITEA_WEBHOOK_SECRET`、具备该仓库工单写入权限的 `GITEA_API_TOKEN`、`AIDC_SITE_URL`、本站专用 `AIDC_TICKET_TOKEN` 和 `AIDC_STATUS_TOKEN`。`AIDC_TICKET_TOKEN` 来自站点的专用 alert 身份。站点 `AIDC_TICKET_ROUTES_FILE` 中配置站点 ID 下的该身份 ID，字段 `url` 指回部署好的桥接 `/status`，`credential_env` 指向保存同一状态口令的变量名。正式环境在受控网络使用 HTTPS。

用 `uvicorn bridge:app` 启动。验证时在指定仓库新建 issue，核对 Swarm 只有一个案号；在 issue 补充一条线索，再核对原案时序和 Gitea 的状态评论。只有案号、阶段、时间和投递标识会由 AIDC 自动发往 Gitea。
