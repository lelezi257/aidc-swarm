"""New write bindings require an attributable outcome and a separate read-only journal."""
from aidc_swarm.actions.receipts import command_action


def validate_reconciliation(config):
    writes = {entry["method"] for entry in config.get("actions", [])}
    for action in config.get("actions", []):
        if action.get("unavailable_reason") or command_action(config, action):
            continue
        rules = action.get("reconciliation", {})
        reads = [entry for entry in config.get("reads", []) if entry["id"] == rules.get("read_binding")]
        valid = (len(reads) == 1 and action.get("action_id_argument") and rules.get("id_argument")
                 and rules.get("id_path") and rules.get("scope_path") and rules.get("checks")
                 and reads[0]["method"] not in writes and reads[0].get("scope") == action.get("scope")
                 and reads[0].get("alert_match") == action.get("alert_match")
                 and not reads[0].get("after_action") and not reads[0].get("unavailable_reason"))
        if not valid:
            raise ValueError(f"动作 {action['id']} 须配置同一对象、按原动作编号核查的独立只读回执")
