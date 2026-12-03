"""Run a deployment-authorized fixed procedure after an exact evidence check."""
from __future__ import annotations

import json
from pathlib import Path

from aidc_swarm.actions.verification import matches
from aidc_swarm.config import deployment_path
from aidc_swarm.site.site_scope import signature
from aidc_swarm.site import initialization
from aidc_swarm.site.connectors import configured


def rules():
    path = deployment_path("automatic_rules")
    return json.loads(Path(path).read_text()) if path else {}


class AutomaticActions:
    def __init__(self, actions):
        self.actions = actions
        self.ledger = actions.ledger

    def candidates(self):
        with self.ledger.transaction() as db:
            return [dict(r) for r in db.execute("""
                SELECT c.tenant,c.id AS case_id,s.id,s.server,s.binding FROM site_actions s JOIN cases c ON c.id=s.case_id
                WHERE s.state='proposed' AND s.sandbox_command IS NULL ORDER BY s.rowid
            """)]

    def policy(self, tenant, server, binding):
        template = initialization.policy(tenant)
        if template and template["recovery"] != "preauthorized":
            return {}
        rule = rules().get(tenant, {}).get(server, {}).get(binding)
        if rule:
            return rule
        if not template:
            return {}
        config = configured(tenant).get(server, {})
        action = next((e for e in config.get("actions", []) if e["id"] == binding), {})
        guard = action.get("automatic_guard")
        if not guard or not guard.get("checks") or not guard.get("read_binding"):
            return {}
        return {**guard, "scope": action["scope"], "method": action["method"],
                "published_signature": signature(server, config, "actions", action)}

    def authorize(self, db, tenant, case, ident, config, entry):
        row = db.execute("SELECT server,binding,requester,sandbox_command FROM site_actions WHERE id=? AND case_id=?",
                         (ident, case)).fetchone()
        rule = self.policy(tenant, row["server"], row["binding"])
        if (not rule or row["sandbox_command"] is not None or entry.get("command_mode") == "proposed"
                or entry.get("method") != rule.get("method") or entry.get("scope") != rule.get("scope")
                or entry.get("method") == "command_run" or not entry.get("verification", {}).get("checks")
                or signature(row["server"], config, "actions", entry) != rule.get("published_signature")):
            raise PermissionError("站点未预授权这一固定动作")
        prior = db.execute("""SELECT 1 FROM events WHERE case_id=? AND kind='action.auto_authorized'
                           AND json_extract(payload,'$.id')<>?""", (case, ident)).fetchone()
        if prior:
            raise PermissionError("本案已用过自动处置，请由值班人处理")
        recent = db.execute("""SELECT 1 FROM events e JOIN cases c ON c.id=e.case_id
                               WHERE c.tenant=? AND e.kind='action.auto_authorized'
                               AND json_extract(e.payload,'$.id')<>?
                               AND json_extract(e.payload,'$.scope')=?
                               AND datetime(e.at)>=datetime('now','-5 minutes')""",
                            (tenant, ident, entry["scope"])).fetchone()
        if recent:
            raise PermissionError("该现场对象近期已有自动处置，请由值班人处理")
        receipt = db.execute("""SELECT e.seq,e.payload,d.agent FROM events e JOIN deliveries d ON d.id=e.delivery
                             WHERE e.case_id=? AND e.kind='evidence.collected'
                             AND json_extract(e.payload,'$.server')=? AND json_extract(e.payload,'$.binding')=?
                             AND datetime(e.at)>=datetime('now','-2 minutes')
                             ORDER BY e.seq DESC LIMIT 1""", (case, row["server"], rule.get("read_binding"))).fetchone()
        if receipt:
            evidence = json.loads(receipt["payload"])
            if (receipt["agent"] == row["requester"] and evidence.get("scope") == entry["scope"]
                    and not evidence.get("evidence_gap") and matches(evidence.get("result"), rule.get("checks", []))):
                return receipt["seq"]
        raise PermissionError("缺少本次提案的合格现场证据")

    async def flush(self):
        for row in self.candidates():
            tenant, case, ident = row["tenant"], row["case_id"], row["id"]
            if not self.policy(tenant, row["server"], row["binding"]):
                continue
            try:
                await self.actions.execute(tenant, case, "site-policy", ident, lambda: None,
                                           automatic=self.authorize)
            except (KeyError, PermissionError, ValueError):
                # Leave the existing proposal for a human. The executor retains its normal
                # terminal/unknown handling once an approved action reaches dispatch.
                continue
