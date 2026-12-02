---
id: S_02_dispatch-admission
title: AIDC 站点派工与恢复契约
type: S
modules: [jiuwenswarm/server/aidc]
---

站点管理员通过 GET 与 PUT /api/site/dispatch 查看和更新派工策略。更新携带当前 revision。版本冲突返回 409。active_limit 为 0 时不设站点上限，暂停时仍接受人工与告警输入。接单事务与派工登记分别持久化；派工号在调用 WorkSwarm 之前登记，重启沿用原消息 ID。老数据里已有的宿主请求计入在途。暂停和降限均允许已受理轮次完成。每份新的子回报重新按队列规则取得名额。租户分别计算并发和积压。处置写入仍遵循 S_01_scene-command-receipts。
