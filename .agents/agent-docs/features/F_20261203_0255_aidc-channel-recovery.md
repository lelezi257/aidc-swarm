---
id: F_20261203_0255_aidc-channel-recovery
title: 微信网关重启后继续办理原案
type: F
modules: [jiuwenswarm/server/aidc]
files: [jiuwenswarm/server/aidc/channels.py, jiuwenswarm/server/aidc/gateway.py]
author: null
author_note: 当前仓库未显式配置 Git 写作者
designs: []
design_note: 对既有工单同案回信与断点恢复契约的补全
---

此前回信依赖收信进程在三分钟内等到结果。现在由站点保存办理进度，网关重连后再领取。不同站点和渠道分别初始化原生适配器的私有配置目录。微信回环复演及企业微信 SDK 边界的验证范围记录在 docs/aidc/README.md。真实平台收发需设备持有人配合。
