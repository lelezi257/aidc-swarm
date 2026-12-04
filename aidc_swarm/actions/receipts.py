"""Normalize a correlated ADX response without trusting an unbound exit code."""
import json


def command_action(config: dict, entry: dict) -> bool:
    return config.get("provider_kind") == "adx" and entry.get("method") == "command_run"


def command_snapshot(receipt: dict, action_id: str, scope: str) -> dict | None:
    if receipt.get("isError"):
        return None
    value = receipt.get("structuredContent")
    if not isinstance(value, dict):
        try:
            value = json.loads(receipt["content"][0]["text"])
        except (ValueError, KeyError, TypeError, IndexError):
            return None
    if not isinstance(value, dict) or value.get("command_id") != action_id or value.get("environment_id") != scope:
        return None
    return value


def command_result(receipt: dict, action_id: str, scope: str) -> dict | None:
    value = command_snapshot(receipt, action_id, scope)
    if value is None or value.get("status", "EXITED") not in {"EXITED", "COMPLETED", "SUCCEEDED", "FAILED", "KILLED", "TIMED_OUT", "CANCELLED"}:
        return None
    if type(value.get("exit_code")) is int or value.get("status") in {"FAILED", "KILLED", "TIMED_OUT", "CANCELLED"}:
        return value
    return None


def summarize_command(result: dict, share_output: bool) -> dict:
    summary = {"exit_code": result.get("exit_code"), "status": result.get("status", "EXITED")}
    if share_output:
        for field in ("stdout", "stderr"):
            text = result.get(field)
            if isinstance(text, str):
                summary[field] = text[:2000]
                if len(text) > 2000:
                    summary[field + "_truncated"] = True
    return summary
