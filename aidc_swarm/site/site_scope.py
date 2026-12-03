"""Match authenticated alert sources to fixed site operations at incident intake."""
from __future__ import annotations

import hashlib
import json
from collections import Counter


def signature(server: str, config: dict, kind: str, entry: dict) -> str:
    destination = {k: v for k, v in config.items() if k not in {"reads", "actions"}}
    operation = {k: v for k, v in entry.items() if k != "cases"}
    data = json.dumps([server, destination, kind, operation], sort_keys=True, ensure_ascii=False)
    return hashlib.sha256(data.encode()).hexdigest()


def match_alert(services: dict, source: str, labels: dict[str, str]) -> list[dict]:
    matches = []
    for server, config in services.items():
        for kind in ("reads", "actions"):
            entries = config.get(kind, [])
            counts = Counter(entry["id"] for entry in entries)
            for entry in entries:
                rule = entry.get("alert_match")
                if not isinstance(rule, dict) or rule.get("source") != source:
                    continue
                required = rule.get("labels")
                if (set(rule) != {"source", "labels"}
                        or not isinstance(entry.get("scope"), str) or not entry["scope"].strip()
                        or counts[entry["id"]] != 1 or not isinstance(required, dict) or not required):
                    continue
                if all(isinstance(v, str) and v and labels.get(k) == v for k, v in required.items()):
                    matches.append({"server": server, "kind": kind, "binding": entry["id"], "scope": entry["scope"],
                                    "source": source, "matched_labels": required, "employees": entry.get("employees", []),
                                    "signature": signature(server, config, kind, entry)})
    return matches


def case_entries(server: str, config: dict, kind: str, case: str, signatures: set[str]) -> dict:
    entries = config.get(kind, [])
    counts = Counter(entry["id"] for entry in entries)
    return {entry["id"]: entry for entry in entries if counts[entry["id"]] == 1
            and (case in entry.get("cases", []) or
                 (signatures and signature(server, config, kind, entry) in signatures))}
