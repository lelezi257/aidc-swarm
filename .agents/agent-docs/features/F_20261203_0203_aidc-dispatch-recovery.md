---
id: F_20261203_0203_aidc-dispatch-recovery
title: 告警积压与派工断点恢复
type: F
modules: [jiuwenswarm/server/aidc]
---

模型故障或批量告警期间，值班人需要继续接单，也要控制尚未发出的员工请求。按站点保留暂停状态与并发上限，复用已有的 WorkSwarm 消息 ID 作为崩溃重试身份。具体契约见 S_02_dispatch-admission；实测数据、回退适用范围与重放备份后告警的限制见 docs/aidc/recovery-run.json 及同目录 README。

实验先在接单后强制中断，再在子回报落盘后、总控尚未受理前中断，分别对照原工单、事件、宿主请求和真实工具轨迹。另以旧镜像在无积压的独立副本读取相同报告，仅覆盖实际演练的这一次版本回退。
