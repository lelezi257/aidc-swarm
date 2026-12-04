"""Tenant-filtered shift overview, projected from durable case and delivery records."""
import json
import time

from aidc_swarm.actions.verification import verification_receipt


def overview(ledger, tenant, member, admin, *, editable_role=True, approval_grant=False):
    with ledger.transaction(write=False) as db:
        rows = db.execute("""
            WITH visible AS (
                SELECT c.*, m.level AS viewer_level FROM cases c
                LEFT JOIN members m ON m.case_id=c.id AND m.principal=?
                WHERE c.tenant=? AND (? OR m.level IS NOT NULL OR EXISTS(
                    SELECT 1 FROM shift_offers s WHERE s.case_id=c.id AND s.recipient=?))
            ), activity AS (
                SELECT e.case_id,MAX(e.seq) AS last_seq,
                    MAX(CASE WHEN e.kind='case.closed' THEN e.seq ELSE 0 END) AS closed_seq,
                    MAX(CASE WHEN e.kind IN ('action.executed','case.manual_recovery_recorded')
                        THEN e.seq ELSE 0 END) AS executed_seq,
                    SUM(e.kind='evidence.collected') AS evidence_count
                FROM visible v JOIN events e ON e.case_id=v.id GROUP BY e.case_id
            ), scopes AS (
                SELECT DISTINCT e.case_id,json_extract(e.payload,'$.scope') AS scope
                FROM visible v JOIN events e ON e.case_id=v.id AND e.kind='evidence.collected'
            ), work AS (
                SELECT d.case_id,COUNT(*) AS active,MAX(EXISTS(
                    SELECT 1 FROM events e WHERE e.delivery=d.id AND e.kind='host.paused')) AS waiting
                FROM visible v JOIN deliveries d ON d.case_id=v.id AND d.terminal IS NULL GROUP BY d.case_id
            ), actions AS (
                SELECT a.case_id,SUM(a.state='proposed') AS pending,
                    SUM(a.state IN ('sending','unknown')) AS unsettled
                FROM visible v JOIN site_actions a ON a.case_id=v.id GROUP BY a.case_id
            )
            SELECT v.chief,v.viewer_level,
                EXISTS(SELECT 1 FROM site_takeovers st WHERE st.case_id=v.id) AS takeover,
                (SELECT action.id FROM site_actions action WHERE action.case_id=v.id AND action.state='unknown'
                    ORDER BY action.rowid DESC LIMIT 1) AS unknown_action,
                (SELECT json_group_array(json_object('id',p.id,'deadline',p.valid_until,
                    'command',p.sandbox_command IS NOT NULL,'requester',p.requester,'reviewer',
                    (SELECT json_extract(e.payload,'$.reviewer') FROM events e
                        WHERE e.case_id=v.id AND e.kind='approval.requested' AND json_extract(e.payload,'$.id')=p.id
                        ORDER BY e.seq DESC LIMIT 1)))
                 FROM site_actions p WHERE p.case_id=v.id AND p.state='proposed' AND p.valid_until>?) AS proposals,
                (SELECT json_extract(payload,'$.deadline') FROM events
                    WHERE case_id=v.id AND kind='observation.scheduled' ORDER BY seq DESC LIMIT 1) AS review_deadline,
                EXISTS(SELECT 1 FROM events WHERE case_id=v.id AND kind='duty.unstaffed') AS unstaffed,
                (SELECT json_extract(payload,'$.recipient') FROM events WHERE case_id=v.id AND
                 kind IN ('duty.paged','duty.fallback','duty.escalated') ORDER BY seq DESC LIMIT 1) AS duty_recipient,
                (SELECT json_extract(e.payload,'$.decision.inaction') FROM events e WHERE e.case_id=v.id AND e.kind='action.proposed' ORDER BY e.seq DESC LIMIT 1) AS inaction,
                (SELECT recipient FROM shift_offers WHERE case_id=v.id) AS handoff_to,
                (SELECT json_extract(e.payload,'$.reviewer') FROM events e JOIN site_actions sa ON sa.case_id=v.id AND sa.id=json_extract(e.payload,'$.id') AND sa.state='proposed' WHERE e.case_id=v.id AND e.kind='approval.requested' ORDER BY e.seq DESC LIMIT 1) AS reviewer,
                COALESCE((SELECT kind='observation.due' FROM events WHERE case_id=v.id
                        AND kind IN ('observation.scheduled','observation.due') ORDER BY seq DESC LIMIT 1),0) AS review_due,
                v.id,v.goal,v.origin,(SELECT MIN(at) FROM events WHERE case_id=v.id) AS opened,l.kind AS last_event,l.at AS updated,a.evidence_count,
                EXISTS(SELECT 1 FROM shift_offers s WHERE s.case_id=v.id) AS handoff, COALESCE(work.active,0) AS active,COALESCE(work.waiting,0) AS waiting,
                COALESCE(actions.pending,0) AS pending,COALESCE(actions.unsettled,0) AS unsettled,
                a.closed_seq>a.executed_seq AS closed,a.executed_seq>0 AS has_execution,
                (SELECT principal FROM members WHERE case_id=v.id AND level='owner') AS owner,
                (SELECT json_group_array(scope) FROM scopes WHERE case_id=v.id AND scope IS NOT NULL) AS scopes
            FROM visible v JOIN activity a ON a.case_id=v.id JOIN events l ON l.seq=a.last_seq
            LEFT JOIN actions ON actions.case_id=v.id LEFT JOIN work ON work.case_id=v.id
            ORDER BY a.last_seq DESC
        """, (member, tenant, admin, member, time.time()))
        items = []
        for row in rows:
            item = dict(row)
            item["scope"] = json.loads(item.pop("scopes"))
            item["waiting"] = bool(item["waiting"])
            item["mine"] = item["owner"] == member
            level = item.pop("viewer_level")
            item["editable"] = admin or (editable_role and level in {"owner", "edit"})
            item["can_accept_handoff"] = (admin or editable_role) and item["handoff_to"] == member
            item["can_approve"] = item["editable"] and approval_grant
            item["proposals"] = json.loads(item["proposals"])
            chief = item.pop("chief")
            if item["has_execution"] and not item["closed"] and not item["unsettled"]:
                try:
                    proof = verification_receipt(db, item["id"], chief)
                except ValueError:
                    proof = None
                if proof:
                    item["verification_seq"] = proof["receipt_seq"]
            items.append(item)
        return items
