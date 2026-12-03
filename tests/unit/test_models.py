import asyncio
import sqlite3
import pytest
from aidc_swarm.agents.models import ModelProfiles


def test_site_secret_and_activation_are_scoped(tmp_path,monkeypatch):
    monkeypatch.setenv("AIDC_MODEL_HOSTS","allowed.example")
    monkeypatch.delenv("AIDC_MODEL",raising=False)
    models=ModelProfiles(tmp_path)
    with pytest.raises(ValueError):
        models.add("west","a","model","https://other.example/v1","test-marker")
    key="opaque-fixture-for-unit-test"
    ident=models.add("west","a","model","https://allowed.example/v1",key)
    assert key not in str(models.list("west"))
    assert key.encode() not in models.db.read_bytes()
    assert models.list("east")==[]
    with pytest.raises(KeyError):
        asyncio.run(models.probe("east",ident))
    with pytest.raises(ValueError):
        models.activate("west",ident)
    with sqlite3.connect(models.db) as db:
        db.execute("UPDATE profiles SET probe='tool_call_ok' WHERE id=?",(ident,))
    models.activate("west",ident)
    assert models.selection("west")==f"model#{ident}"
    assert models.selection("east") is None
    assert models.entries(lambda:[])[ident]["model_client_config"]["api_key"]==key


def test_rotated_key_preserves_old_employee_and_never_crosses_site_or_endpoint(tmp_path,monkeypatch):
    monkeypatch.setenv("AIDC_MODEL_HOSTS","one.test,two.test")
    profiles=ModelProfiles(tmp_path)
    original=profiles.add("west","old","m","https://one.test/v1","key-one")
    second=profiles.new_revision("west",original,"new","m","https://one.test/v1","")
    assert profiles.cipher.decrypt(profiles.row("west",second)["credential"]) == b"key-one"
    with pytest.raises(ValueError):
        profiles.new_revision("west",original,"new","m","https://two.test/v1","")
    with pytest.raises(KeyError):
        profiles.new_revision("east",original,"new","m","https://one.test/v1","")
    with profiles.connect() as db:
        db.execute("UPDATE profiles SET probe='tool_call_ok' WHERE id=?", (original,))
    profiles.activate("west",original)
    with pytest.raises(ValueError):
        profiles.delete_draft("west",original)
    profiles.delete_draft("west",second)
    assert profiles.selection("west") == f"m#{original}"
