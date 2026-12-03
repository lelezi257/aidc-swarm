from aidc_swarm.intake.alerts import Notification, ingest
from aidc_swarm.cases.cases import CaseLedger


def test_repeated_firing_resolution_and_new_lifetime(tmp_path):
    ledger = CaseLedger(tmp_path / "site.db")

    def open_case(key, text, labels, material):
        return ledger.open("west", "alert", key, text, "chief", {},
                           alert_snapshot={"bindings": [], "alert": material})

    def notify(status, ts, note=""):
        body = Notification.model_validate(
            {
                "version": "4",
                "alerts": [
                    {
                        "status": status,
                        "fingerprint": "ff",
                        "startsAt": ts,
                        "labels": {"alertname": "StorageTimeout", "resource": "vol-2"},
                        "annotations": {"description": note},
                    }
                ],
            }
        )
        return ingest(body, ledger, "west", "monitor", open_case)[0]

    first = "2026-11-30T12:00:00Z"
    case = notify("firing", first, "first")["id"]
    assert notify("firing", first, "first")["id"] == case
    assert len(ledger.outstanding()) == 1
    assert notify("firing", first, "updated")["id"] == case
    assert notify("resolved", first)["id"] == case
    assert notify("resolved", first)["id"] == case
    assert len(ledger.outstanding()) == 3
    second = "2026-11-30T22:00:00Z"
    assert notify("resolved", second)["status"] == "no_open_case"
    assert notify("firing", second)["id"] != case
