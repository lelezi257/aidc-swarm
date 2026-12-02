"""Separate the fields authorized for the case from a source-controlled evidence original."""
import json


def evidence_policy(entry):
    if "original_grant" not in entry and "summary_fields" not in entry:
        return None
    grant = entry.get("original_grant")
    fields = entry.get("summary_fields", {})
    if not isinstance(grant, str) or not grant.strip() or not isinstance(fields, dict):
        raise ValueError("Invalid original evidence policy")
    for label, path in fields.items():
        if (not isinstance(label, str) or not label or not isinstance(path, list) or not path
                or any(type(part) not in (str, int) for part in path)):
            raise ValueError("Invalid evidence summary projection")
    return grant, fields


def public_result(body, fields):
    """Project explicitly permitted scalar observations, keeping nested raw payloads private."""
    selected = {}
    for label, path in fields.items():
        value = body
        try:
            for part in path:
                value = json.loads(value) if part == "$json" else value[part]
        except (ValueError, TypeError, KeyError, IndexError):
            continue
        if type(value) in {int, float, bool, str}:
            selected[label] = value
    return selected


def shared_receipt(body, encoded, policy):
    if policy is None:
        return body, None
    grant, fields = policy
    return public_result(body, fields), (grant, encoded)
