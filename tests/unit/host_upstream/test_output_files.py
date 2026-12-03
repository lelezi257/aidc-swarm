"""JM-09 / PA-08: shared workspace outputs, paused handoff and file deliveries."""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock
import pytest
from aidc_swarm.host.execution_models import (
    AccessSnapshot,
    ConversationRef,
    RequestRouteSnapshot,
    build_execution_context,
)
from aidc_swarm.host.execution_repository import ExecutionRepository
from aidc_swarm.host.models import PersistentAgentError
from aidc_swarm.host.output_files import (
    WorkspaceOutputFiles,
    workspace_output_key,
)
from aidc_swarm.host.ports.commit import CommitQueue, HostCommitPort
from aidc_swarm.host.ports.workspace_access import WORKSPACE_READ, WorkspaceStore
from aidc_swarm.host.spec_provider import publish_spec

from openjiuwen.core.foundation.llm import ModelClientConfig, ModelRequestConfig
from openjiuwen.harness import persistent_agent as core
from openjiuwen.harness.schema.deep_agent_spec import TeamModelConfig

NS = "workspace-1"
AGENT = "mate_dev"
NOW = datetime(2026, 10, 16, 9, 0, tzinfo=timezone.utc)
CONTENT = b"weekly report\n"


FILE_REF = "sha256:" + hashlib.sha256(CONTENT).hexdigest()
SNAPSHOT = publish_spec(
    AGENT,
    "v1",
    {
        "card": {"id": AGENT, "name": "研发员工", "description": "研发"},
        "system_prompt": "你是研发员工。",
        "model": TeamModelConfig(
            model_client_config=ModelClientConfig(
                client_id=f"jiuwenmate:{AGENT}",
                client_provider="OpenAI",
                api_key="sk-test",
                api_base="https://example.invalid/v1",
                model_name="deepseek",
            ),
            model_request_config=ModelRequestConfig(model="deepseek"),
        ),
    },
)


def _access(*features: str) -> AccessSnapshot:
    scope = frozenset({"chat", *features})
    return AccessSnapshot(
        principal_ref="user-1", startup_scope=scope, source_scope=scope, policy_revision="policy-1"
    )


def _accept(repository, source_ref, *, access=None, route=None, request_input=None):
    request_input = request_input or core.RequestInput(kind="scheduled", text="整理周报", reply_target="reply-1")
    conversation = (
        ConversationRef.group("cid_group")
        if request_input.kind == "group_message"
        else ConversationRef.web("conv-1")
    )
    session = repository.resolve_session(NS, AGENT, conversation, now=NOW)
    state, _ = repository.accept_request(
        session,
        snapshot=SNAPSHOT,
        source_ref=source_ref,
        access=access or _access(WORKSPACE_READ),
        request_input=request_input,
        received_at=NOW,
        route_snapshot=route or RequestRouteSnapshot(channel="web", target_id="conv-1", source_message_id="m-1"),
    )
    return state


def _start(repository, state):
    execution = repository.start_execution(NS, state.record.request_id, now=NOW)
    return build_execution_context(state.record, execution, capability_snapshot=SNAPSHOT.enabled_features)


def _file_event(
    execution, seq, *, output_id="out-file", file_ref=FILE_REF, size=len(CONTENT),
    caption="本周周报", file_path="output/周报.md", share_mode="attachment",
):
    payload = {
        "output_id": output_id,
        "target_ref": "reply-1",
        "share_mode": share_mode,
        "file_ref": file_ref,
        "file_path": f"sessions/{execution.session_id}/{file_path}",
        "file_size": size,
    }
    if caption is not None:
        payload["text"] = caption
    return core.AgentEvent.create(
        execution,
        event_type=core.EventType.OUTPUT_PROPOSED,
        local_seq=seq,
        occurred_at=NOW,
        visibility="candidate",
        payload=payload,
    )


def _final(execution, seq, refs=("out-file",)):
    return core.AgentEvent.create(
        execution,
        event_type=core.EventType.EXECUTION_FINAL,
        local_seq=seq,
        occurred_at=NOW,
        payload={"status": "completed", "output_refs": refs},
    )


def _paused(execution, seq, refs=("out-file",)):
    return core.AgentEvent.create(
        execution,
        event_type=core.EventType.EXECUTION_PAUSED,
        local_seq=seq,
        occurred_at=NOW,
        payload={"reason": "budget_denied", "detail": "额度不足", "output_refs": refs},
    )


@pytest.fixture
async def host(tmp_path):
    repository = ExecutionRepository(tmp_path / "agents.sqlite3")
    workspaces = WorkspaceStore(tmp_path / "workspaces")
    for conversation in (ConversationRef.group("cid_group"), ConversationRef.web("conv-1")):
        session = repository.resolve_session(NS, AGENT, conversation, now=NOW)
        office = workspaces.ensure_session(NS, AGENT, session.session_id)
        (office / "output" / "周报.md").write_bytes(CONTENT)
    files = WorkspaceOutputFiles(workspaces)
    queue = CommitQueue(repository)
    await queue.start()
    yield SimpleNamespace(
        repository=repository,
        queue=queue,
        port=HostCommitPort(repository, queue, files=files),
        files=files,
        office=office,
        data_dir=tmp_path,
    )
    await queue.aclose()


async def test_file_changed_after_handoff_keeps_the_ending_unrecorded(host):
    state = _accept(host.repository, "web:m-1")
    execution = _start(host.repository, state)
    (host.office / "output" / "周报.md").write_bytes(b"changed before saving")

    await host.port.record(execution, _file_event(execution, 1))
    await host.queue.drain()
    with pytest.raises(PersistentAgentError) as caught:
        await host.port.record(execution, _final(execution, 2))

    assert caught.value.code == "OUTPUT_FILE_MISMATCH"
    log = await host.port.read_execution_log(execution, execution.execution_id)
    assert log == ()
    assert host.repository.result_deliveries(NS, state.record.request_id) == []


async def test_file_outside_the_read_scope_is_not_saved(host):
    state = _accept(host.repository, "web:m-1", access=_access())
    execution = _start(host.repository, state)

    await host.port.record(execution, _file_event(execution, 1))
    with pytest.raises(PersistentAgentError) as caught:
        await host.port.record(execution, _final(execution, 2))

    assert caught.value.code == "OUTPUT_FILE_FORBIDDEN"


async def test_file_candidate_outside_shared_output_is_not_handed_off(host):
    state = _accept(host.repository, "web:non-output-file")
    execution = _start(host.repository, state)

    await host.port.record(execution, _file_event(execution, 1, file_path="reports/周报.md"))
    await host.queue.drain()

    with pytest.raises(PersistentAgentError) as caught:
        await host.port.record(execution, _final(execution, 2))

    assert caught.value.code == "OUTPUT_FILE_FORBIDDEN"
    assert await host.port.read_execution_log(execution, execution.execution_id) == ()


async def test_a_later_execution_may_propose_the_same_output_only_with_the_same_content(host):
    state = _accept(host.repository, "web:m-1")
    first = _start(host.repository, state)
    await host.port.record(first, _file_event(first, 1))
    await host.port.record(first, _paused(first, 2, refs=()))
    # Continuation is not opened yet (JM-13); requeue the Request to start its next Execution.
    with host.repository._transaction() as conn:
        conn.execute("UPDATE requests SET status = 'queued' WHERE request_id = ?", (state.record.request_id,))
    second = _start(host.repository, state)

    await host.port.record(second, _file_event(second, 1))
    await host.port.record(second, _final(second, 2))
    deliveries = host.repository.result_deliveries(NS, state.record.request_id)
    assert len(deliveries) == 2
    assert len([row for row in deliveries if row["notice_text"] is None]) == 1
    assert len([row for row in deliveries if row["notice_text"] is not None]) == 1

    other = _file_event(second, 3, caption="另一份说明")
    with pytest.raises(PersistentAgentError) as caught:
        host.repository.record_events([other], now=NOW)
    assert caught.value.code == "CONFLICT"


def test_workspace_output_key_rejects_paths_outside_output():
    with pytest.raises(PersistentAgentError) as caught:
        workspace_output_key(NS, AGENT, "reports/周报.md", FILE_REF, len(CONTENT))
    assert caught.value.code == "OUTPUT_FILE_INVALID"
