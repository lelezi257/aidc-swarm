import asyncio
import sqlite3
import pytest
from jiuwenswarm.server.aidc.models import ModelProfiles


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
