"""Owner Web decisions must resume through the runtime serving the original channel."""

import asyncio
from dataclasses import replace
from unittest.mock import AsyncMock, Mock

import pytest

from aidc_swarm.host.permission_approval_repository import PermissionApprovalRepository
from .test_permission_approvals import NOW, paused_request
from .test_session_scheduler import Host


@pytest.mark.parametrize("channels,channel,expected", [
    (frozenset({"web"}), "feishu", False),
    (frozenset({"web"}), "dingtalk", False),
    (frozenset({"web"}), "web", True),
    (frozenset({"feishu", "dingtalk", "welink"}), "web", False),
    (frozenset({"feishu", "dingtalk", "welink"}), "feishu", True),
    (frozenset({"feishu", "dingtalk", "welink"}), "dingtalk", True),
])
async def test_resume_is_owned_by_the_original_channel_runtime(tmp_path, channels, channel, expected):
    manager = Host(tmp_path).manager
    manager._approval_channels = channels
    manager._resume_permission_approval = AsyncMock()
    state, event = paused_request(channel="web" if channel == "web" else "feishu",
                                 app_id=None if channel == "web" else "app-1")
    state = replace(state, record=replace(state.record, route_snapshot=replace(state.record.route_snapshot, channel=channel)))
    manager._sessions.get_request = Mock(return_value=state)
    approval = PermissionApprovalRepository(tmp_path / "approval.sqlite3").create(state, event, now=NOW)
    manager._schedule_permission_resume(approval)
    await asyncio.gather(*manager._permission_resume_tasks.values())
    assert manager._resume_permission_approval.await_count == int(expected)
