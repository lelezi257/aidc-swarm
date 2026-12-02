---
id: F_20261203_0138_aidc-scene-reconciliation
title: AIDC 按原动作编号核对未知结果
type: F
author: lzc
author_email: lzc@lzcdeMacBook-Pro.local
designs: []
design_note: 实现工作区 AIDC Swarm 产品技术方案 G3 既定的回执丢失分支。
modules: [jiuwenswarm/server/aidc]
files:
  - jiuwenswarm/server/aidc/actions.py
  - tests/integration_tests/aidc/test_action_receipts.py
---

# 现场回执丢失后的办理

原逻辑只检查 MCP 信封是否报错。现场已写但返回待定时，会误记已执行。旧 Edit 由同一成员的多个浏览器窗口共享。

改动采用已发布的站点回执规则和现场动作编号，区分提交、确认执行与独立业务复验。连接器缺少查询能力时，保持待核查。生效契约见 S_01_scene-command-receipts。

在隔离测试中，独立 MCP 子进程先记录真实文件写入，然后分别返回待定状态和直接退出。API 重复批准后外部文件都只有一行。错编号、错对象和未完成结果均保持待核查；真实回执更新工单。现场未提供业务复验时，结案返回 409。浏览器操作验证了审批、核查和同页打开报告。该用例验证 MCP 传输与本站处置逻辑；客户的外部变更系统须提供自己的只读执行记录和可信资源标识。
