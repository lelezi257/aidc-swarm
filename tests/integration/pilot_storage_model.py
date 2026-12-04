"""A deterministic browser acceptance model for the external storage drill."""
import json

from pilot_site_fixture import Wire


class StorageModel(Wire):
    def choose(self, body):
        tools = {item["function"]["name"]: item["function"] for item in body.get("tools", [])}
        if "site_connection_check" in tools:
            return "site_connection_check", {}
        messages = body["messages"]
        start = max(i for i, item in enumerate(messages) if item["role"] == "user")
        latest = str(messages[start]["content"])
        called = [(call["function"]["name"], json.loads(call["function"]["arguments"]))
                  for item in messages[start:] for call in item.get("tool_calls", [])]
        candidates = []
        if "delegate_task" in tools and "安排独立复验" in latest:
            candidates.append(("delegate_task", {"worker": self.server.verifier, "question": "storage:verify"}))
        elif "delegate_task" in tools and '"workers"' in latest:
            candidates.append(("delegate_task", {"worker": self.server.investigator, "question": "storage:inspect"}))
        elif "storage:inspect" in latest:
            refs = tools.get("read_case_experience", {}).get("parameters", {}).get("properties", {}).get("ref", {}).get("enum", [])
            candidates.extend(("read_case_experience", {"ref": ref}) for ref in self.server.refs if ref in refs)
            candidates.append(("read_site_evidence", {"server": "store-ops", "binding": "sample"}))
            candidates.append(("request_site_action", {"server": "store-ops", "binding": "recover",
                "evidence": "当前卷的实际读取耗时超过恢复阈值，请批准已登记的固定处置。"}))
        elif "storage:verify" in latest:
            candidates.append(("read_site_evidence", {"server": "store-ops", "binding": "live-read"}))
            candidates.append(("deliver_case_attachment", {"name": "storage-verification.md",
                               "markdown": "# 存储独立复验\n已从原卷重新读取文件，回执见工单。"}))
        return next(((tool, args) for tool, args in candidates if tool in tools and (tool, args) not in called), None)
