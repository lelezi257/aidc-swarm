import asyncio
from collections import Counter
from datetime import datetime, timezone

import pytest
from openjiuwen.harness.persistent_agent import DirectMessageSource, RequestInput

from aidc_swarm.host.execution_models import AccessSnapshot, ConversationRef
from aidc_swarm.host.execution_repository import ExecutionRepository
from aidc_swarm.host.session_scheduler import SchedulerLimits, SessionScheduler
from aidc_swarm.host.spec_provider import ConfigSnapshot


@pytest.mark.asyncio
async def test_chief_can_serve_two_cases_while_worker_limit_is_one(tmp_path):
    release = asyncio.Event()
    finished = []

    class BlockingDriver:
        def new_handle(self):
            return object()

        async def run(self, state, execution, handle):
            await release.wait()
            finished.append(state.record.source_ref)
            return "completed"

    repository = ExecutionRepository(tmp_path / "host.db")
    scheduler = SessionScheduler(repository, BlockingDriver(),
                                 limits=SchedulerLimits(max_running=3, max_running_per_agent=1),
                                 employee_limit=lambda tenant, agent: 2 if agent == "chief" else 1)
    scheduler.start()
    now = datetime.now(timezone.utc)
    access = AccessSnapshot(principal_ref="operator", policy_revision="v1",
                            source_scope=frozenset(), startup_scope=frozenset())
    for i, agent in enumerate(("chief", "chief", "chief", "worker", "worker")):
        key = f"case-{i}"
        session = repository.resolve_session("site", agent, ConversationRef.web(key), now=now)
        source = DirectMessageSource(message_id=key, sender_id="operator", sender_name="Operator", received_at=now)
        message = RequestInput(kind="direct_message", text="investigate", source=source, reply_target=key)
        snapshot = ConfigSnapshot(agent_id=agent, config_version="v1", spec_json="{}",
                                  fingerprint="test", enabled_features=frozenset())
        await scheduler.accept(session, snapshot=snapshot, access=access,
                               request_input=message, source_ref=key, received_at=now)
    assert Counter(state.record.agent_id for state in scheduler.running) == {"chief": 2, "worker": 1}
    release.set()
    await asyncio.wait_for(scheduler.drain(), timeout=5)
    assert sorted(finished) == [f"case-{i}" for i in range(5)]
