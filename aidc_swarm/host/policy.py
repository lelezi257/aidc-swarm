"""Read operator-supplied permission rules before freezing an employee version."""
import json
import os
from pathlib import Path


def shipped_rules(*, include_site_action=True) -> dict:
    tools = [
        "delegate_task", "read_case_input", "read_site_evidence",
        "read_case_experience", "deliver_case_attachment", "request_sandbox_command",
        "read_file", "list_skill", "skill_tool", "skill_index",
    ]
    if include_site_action:
        tools.append("request_site_action")
    return {"schema": "tiered_policy", "defaults": {"*": "ask"}, "tools": dict.fromkeys(tools, "allow")}


def permission_rules() -> dict:
    source = os.getenv("AIDC_HOST_POLICY_FILE")
    if not source:
        return shipped_rules()
    rules = json.loads(Path(source).read_text())
    if not isinstance(rules, dict):
        raise ValueError("AIDC_HOST_POLICY_FILE must contain an object")
    return rules
