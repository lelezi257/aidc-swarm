"""Render the stored case observations, receipts and host trace as a Markdown handoff."""
import json


def render_report(case: str, events: list[dict], executions: list[dict], *, attempts=None) -> str:
    lines = [f"# {case}", "", "## 任务与复验", ""]
    timeline = []
    reads = []
    actions = {}
    evidence = []
    manual_reviews = []
    closure = None
    for event in events:
        kind = event["kind"]
        payload = json.loads(event["payload"])
        seq = event["seq"]
        if kind == "intake.queued":
            lines.append(json.loads(payload["text"])["goal"])
        elif kind == "site.matched":
            scopes = sorted({item["scope"] for item in payload["bindings"]})
            lines.append(f"受理来源 {payload['source']} · 匹配的现场范围 {'、'.join(scopes) or '无'} · "
                         f"[记录 {seq}](#event-{seq})")
        elif kind == "action.proposed":
            actions[payload["id"]] = {"description": payload.get("description",payload["id"]), "state": "待审批", "seq": seq}
        elif kind in {"action.approved","action.dispatching","action.executed","action.unknown","action.failed","action.denied","action.expired","action.rejected","action.not_executed"}:
            state = {"action.approved":"已批准","action.dispatching":"开始下发","action.executed":"已取得执行回执",
                     "action.expired":"已过期","action.rejected":"已退回 · "+payload.get("reason",""),
                     "action.unknown":"结果未知，待核查","action.failed":"工具报错","action.denied":"下发前已拦截",
                     "action.not_executed":"确认未执行"}
            if payload["id"] in actions:
                label = "人工核查 · " + state[kind] if payload.get("receipt",{}).get("manual") else state[kind]
                actions[payload["id"]].update(state=label,seq=seq)
        if kind == "action.approved" and payload.get("via") == "takeover":
            lines.append(f"接管处置由 {payload['by']} 批准 · [记录 {seq}](#event-{seq})")
        elif kind == "action.checked":
            if payload.get("sha256"):
                lines.append(f"外部回执 · 原动作 `{payload['id']}` · [记录 {seq}](#event-{seq})")
        elif kind == "action.manual_review":
            status = {"executed":"确认执行", "not_executed":"确认未执行", "unknown":"仍待核查"}[payload["outcome"]]
            manual_reviews.append(f"- [记录 {seq}](#event-{seq}) · {payload['actor']} · {status} · 来源 {payload['source']} · {payload['reason']}")
        elif kind == "evidence.failed":
            reason = {
                "missing_required_argument": f"缺少参数 {payload.get('field', '')}",
                "mcp_transport_error": "现场连接或调用链路失败，未取得回执",
                "read_only_declaration_changed": "连接器不再声明此工具只读，已拦截",
            }.get(payload["reason"], "现场工具返回错误")
            evidence.append(f"- [记录 {seq}](#event-{seq}) · {payload['scope']} · {payload['method']} · 取证失败，{reason}")
        elif kind in {"evidence.collected","action.checked"}:
            verdict = f"复验{attempts[seq]} · " if attempts and seq in attempts else ""
            evidence.append(f"- [记录 {seq}](#event-{seq}) · {verdict}{payload.get('scope','')} · "
                            f"{payload.get('server','')} / {payload.get('method','')} · "
                            f"{payload.get('sha256') or payload.get('query_error','无校验值')}")
        elif kind == "case.closed":
            if payload.get("mode") == "diagnosis":
                closure = f"值班人 {payload['accepted_by']} 确认结案 · 无现场动作。\n\n{payload['reason']}"
            elif payload.get("mode") == "manual":
                closure = (f"值班人 {payload['accepted_by']} 依据[记录 {payload['receipt_seq']}]"
                           f"(#event-{payload['receipt_seq']})确认业务恢复，现场人工处置见"
                           f"[记录 {payload['manual_record']}](#event-{payload['manual_record']})。")
            else:
                closure = f"值班人 {payload['accepted_by']} 依据[记录 {payload['receipt_seq']}](#event-{payload['receipt_seq']})确认复验通过。"
        timeline.extend([f"### <a id=\"event-{seq}\"></a>{seq} · {kind} · {event['at']} UTC",
                         "", event["payload"], ""])
    lines.extend(["", closure or "尚无按本案验收条件确认结案的记录。", "", "## 现场处置", ""])
    for action in actions.values():
        lines.append(f"- {action['description']} · {action['state']} · [记录 {action['seq']}](#event-{action['seq']})")
    lines.extend(manual_reviews)
    if not actions:
        lines.append("本案尚无动作提案。")
    for event in executions:
        if event["kind"] == "tool.completed" and event.get("status") == "succeeded":
            for ref in event.get("referenced_documents", []):
                reads.append(f"- {event.get('occurred_at','')} · {event['agent']} · {event['tool']} · {ref} · 宿主事件 {event['event']}")
    lines.extend(["", "## 现场证据与对账查询", "", *(evidence or ["尚无现场回执。"]),
                  "", "## 员工实际读取的经验", "", *(reads or ["尚无带文档引用的成功读取记录。"]),
                  "", "## 原始工单时间线", "", *timeline])
    return "\n".join(lines)
