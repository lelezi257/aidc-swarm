---
id: S_01_scene-command-receipts
title: AIDC 现场处置与回执契约
type: S
author: lzc
author_email: lzc@lzcdeMacBook-Pro.local
modules: [jiuwenswarm/server/aidc]
files:
  - jiuwenswarm/server/aidc/actions.py
  - jiuwenswarm/server/aidc/verification.py
  - jiuwenswarm/server/aidc/report.py
---

# 现场处置与回执

会话的 Edit 绑定成员、案件和窗口，过期或人工接管后须重新打开。升级后旧的成员级 Edit 自动失效。批准属于一条不可重用到其他提案的动作编号。下发前重新核验当前权限。接管只能阻止尚未提交的写操作。

只有站点声明的执行回执条件全部匹配，才能记为已执行。外部是否已经发生变更没有可靠答案时，重放批准只返回原状态。对账只读，按原编号查询，再比对外部返回的编号、对象和完成条件；核对失败时维持待核查。在确定下发前被拒后，可以生成新编号并重审。

工单报告引用实际的事件序号、现场回执摘要及宿主记录的经验引用。独立验证要求业务检查发生在取得执行回执之后。接口示例及迁移说明见 docs/aidc/README.md。
