---
id: S_03_channel-delivery
title: 同案私聊与回信确认
type: S
modules: [jiuwenswarm/server/aidc]
files: [jiuwenswarm/server/aidc/channels.py, jiuwenswarm/server/aidc/gateway.py]
author: null
author_note: 当前仓库未显式配置 Git 写作者
---

每条私聊按站点、渠道、账号、平台消息号受理一次。站点加密保存回信路由。绑定、成员及案件权限在受理和出站时均需核对。网关按自己的服务身份和机器人身份领取回信，仅在本轮及其子轮次全部成功时领取。领取后删除路由，结果不明时留待核查。仅原渠道身份及获准账号可以确认，确认不产生新员工请求。
