"""Tenant-filtered shift overview, projected from durable case and delivery records."""
import json


def overview(ledger, tenant, member, admin):
    with ledger.transaction() as db:
        rows = db.execute("""
            WITH visible AS (
                SELECT c.* FROM cases c WHERE c.tenant=? AND (? OR EXISTS(
                    SELECT 1 FROM members m WHERE m.case_id=c.id AND m.principal=?) OR EXISTS(
                    SELECT 1 FROM shift_offers s WHERE s.case_id=c.id AND s.recipient=?))
            ), activity AS (
                SELECT e.case_id,MAX(e.seq) AS last_seq,
                    MAX(CASE WHEN e.kind='case.closed' THEN e.seq ELSE 0 END) AS closed_seq,
                    MAX(CASE WHEN e.kind='action.executed' THEN e.seq ELSE 0 END) AS executed_seq,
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
            SELECT EXISTS(SELECT 1 FROM events WHERE case_id=v.id AND kind='duty.unstaffed') AS unstaffed,
                (SELECT json_extract(payload,'$.recipient') FROM events WHERE case_id=v.id AND
                 kind IN ('duty.fallback','duty.escalated') ORDER BY seq DESC LIMIT 1) AS duty_recipient,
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
        """, (tenant, admin, member, member))
        items = []
        for row in rows:
            item = dict(row)
            item["scope"] = json.loads(item.pop("scopes"))
            item["waiting"] = bool(item["waiting"])
            item["mine"] = item["owner"] == member
            items.append(item)
        return items
