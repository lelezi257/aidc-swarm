"""Run one Execution through agent-core and report how it ended.

The driver builds this Execution's ports (the shared commit and budget ports, a
window backend bound to its own Session and the read scope of its colleague's
office directory), consumes core's event stream to the
end, and maps the terminal event to a Request outcome. When the stream ends,
core has already released its instance. Whatever happens, candidate copies are
forgotten and admitted model calls that were never reported are settled as
unknown usage. The driver never changes the Request's state itself.
"""

from __future__ import annotations

from dataclasses import replace

import asyncio
import logging
from collections.abc import AsyncIterator, Awaitable, Callable
from contextlib import aclosing
from datetime import datetime, timezone
from types import SimpleNamespace
from typing import Literal

from openjiuwen.harness import persistent_agent as core

from aidc_swarm.host.budget_repository import BudgetRepository
from aidc_swarm.host.execution_models import ExecutionRecord, RequestRecord, RequestState, build_execution_context
from aidc_swarm.host.execution_repository import ExecutionRepository
from aidc_swarm.host.ports.budget import HostBudgetPort
from aidc_swarm.host.ports.commit import CommitQueue, HostCommitPort
from aidc_swarm.host.ports.window_backend import WindowBackendStore
from aidc_swarm.host.ports.workspace_access import HostWorkspaceAccess, WorkspaceStore
from aidc_swarm.host.spec_provider import ConfigSnapshot, CONTINUATION_CHAIN_LIMIT, build_invocation
from aidc_swarm.host.permission_cleanup import discard_permission_confirmation
from aidc_swarm.host.models import PersistentAgentError
from aidc_swarm.host.dropped_stream_retry import install_dropped_stream_retry
from aidc_swarm.host.permission_runtime import EMPLOYEE_PERMISSION_RAIL_FACTORY
from aidc_swarm.host.permission_approval_repository import PermissionApprovalRepository

install_dropped_stream_retry()

logger = logging.getLogger(__name__)

AbortReason = Literal["cancel", "stop"]
ExecuteEntry = Callable[..., AsyncIterator[core.AgentEvent]]
AbortEntry = Callable[..., Awaitable[None]]
SnapshotSource = Callable[[str, str, str], ConfigSnapshot]
_TERMINAL = frozenset({core.EventType.EXECUTION_FINAL, core.EventType.EXECUTION_PAUSED})


def _utc_now() -> datetime:
    return datetime.now(timezone.utc)


def _default_execute(spec, context, inputs) -> AsyncIterator[core.AgentEvent]:
    return core.execute_persistent_request(spec, context, inputs)


async def _default_abort(context, *, reason: AbortReason) -> None:
    await core.abort_persistent_request(context, reason=reason)


def outcome_of(terminal: core.AgentEvent | None) -> str:
    """Request outcome for the Execution's terminal event; none at all means it failed."""
    if terminal is None:
        return "failed"
    if terminal.event_type == core.EventType.EXECUTION_FINAL:
        return terminal.payload.status
    return "stopped" if terminal.payload.reason == "stopped" else "paused"


class ExecutionHandle:
    """Control of one running Execution; a reason given before core starts is handed over on start."""

    def __init__(self, abort: AbortEntry) -> None:
        self._abort = abort
        self._context: core.PersistentBuildContext | None = None
        self.reason: AbortReason | None = None

    async def abort(self, reason: AbortReason) -> None:
        if self.reason is None:
            self.reason = reason
        if self._context is not None:
            await self._abort(self._context, reason=reason)

    async def attach(self, context: core.PersistentBuildContext) -> None:
        self._context = context
        if self.reason is not None:
            await self._abort(context, reason=self.reason)


class ExecutionDriver:
    def __init__(
        self,
        *,
        snapshots: SnapshotSource,
        prepare_spec=None,
        commit_port: HostCommitPort,
        queue: CommitQueue,
        budget_port: HostBudgetPort,
        budgets: BudgetRepository,
        windows: WindowBackendStore,
        workspaces: WorkspaceStore,
        sessions: ExecutionRepository | None = None,
        execute: ExecuteEntry = _default_execute,
        abort: AbortEntry = _default_abort,
        clock: Callable[[], datetime] = _utc_now,
        permission_approvals: PermissionApprovalRepository | None = None,
        group_sharing=None,
    ) -> None:
        self._snapshots = snapshots
        self._commit_port = commit_port
        self._queue = queue
        self._budget_port = budget_port
        self._budgets = budgets
        self._windows = windows
        self._workspaces = workspaces
        self._sessions = sessions
        self._execute = execute
        self._abort = abort
        self._clock = clock
        self._prepare_spec = prepare_spec
        self._permission_approvals = permission_approvals
        self._group_sharing = group_sharing

    def new_handle(self) -> ExecutionHandle:
        return ExecutionHandle(self._abort)

    async def _prepare_runtime_spec(self, spec, context, record):
        if self._prepare_spec is not None:
            return await self._prepare_spec(spec, context, record)
        return spec.model_copy(update={"enable_sys_operation": False}) if spec.enable_sys_operation else spec

    async def permission_cleanup_fingerprint(self, record, approval) -> str:
        """Read durable identity; reconstruct legacy records through the same trusted preparation path."""
        saved = await asyncio.to_thread(
            self._sessions.runtime_fingerprint, record.namespace_id, record.request_id, approval.execution_id,
        )
        if saved is not None:
            return saved
        snapshot = await asyncio.to_thread(self._snapshots, record.namespace_id, record.agent_id, record.config_version)
        if (snapshot.agent_id, snapshot.config_version, snapshot.fingerprint) != (
            record.agent_id, record.config_version, record.config_fingerprint,
        ):
            raise PersistentAgentError("approval configuration does not match the original request", code="INVALID_CONFIG")
        spec = snapshot.load_spec()
        if spec.continuation_chain_limit is None:
            spec = spec.model_copy(update={"continuation_chain_limit": CONTINUATION_CHAIN_LIMIT})
        executions = await asyncio.to_thread(self._sessions.executions, record.namespace_id, record.request_id)
        execution = next((item for item in executions if item.execution_id == approval.execution_id), None)
        if execution is None:
            raise PersistentAgentError("approval execution is not part of this request", code="NOT_FOUND")
        context = SimpleNamespace(
            execution=build_execution_context(record, execution, capability_snapshot=snapshot.enabled_features),
            extras={},
        )
        spec = await self._prepare_runtime_spec(spec, context, record)
        return spec.fingerprint()

    async def run(self, state: RequestState, execution: ExecutionRecord, handle: ExecutionHandle) -> str:
        record = state.record
        context = None
        try:
            window_generation = ''
            if self._group_sharing is not None:
                window_generation = await asyncio.to_thread(
                    self._group_sharing.repository.bind_request_window,
                    record.namespace_id, record.agent_id, record.session_id, record.request_id,
                )
            self._workspaces.ensure_session(record.namespace_id, record.agent_id, record.session_id)
            snapshot = await asyncio.to_thread(
                self._snapshots, record.namespace_id, record.agent_id, record.config_version
            )
            published_spec = snapshot.load_spec()
            permission_profile = getattr(published_spec, "permission_profile", "default")
            workspace = HostWorkspaceAccess(
                self._workspaces,
                record.namespace_id,
                record.agent_id,
                knowledge_root=snapshot.knowledge_root,
                permission_profile=permission_profile,
                enforce_session_boundary=record.request_input.kind == "group_message",
            )
            ports = core.PersistentPorts(
                commit=self._commit_port,
                budget=self._budget_port,
                window_backend=self._windows.bind(
                    record.namespace_id, record.agent_id, record.session_id, generation=window_generation,
                ),
                workspace_access=workspace,
                workspace_write_access=workspace,
                permission_rail_factory=EMPLOYEE_PERMISSION_RAIL_FACTORY,
            )
            spec, context = build_invocation(
                snapshot,
                record,
                execution,
                ports=ports,
            )
            spec = await self._prepare_runtime_spec(spec, context, record)
            await handle.attach(context)
            inputs = record.request_input
            terminal = None
            approval = (
                await asyncio.to_thread(
                    self._permission_approvals.resume_reply, record.namespace_id, record.request_id
                )
                if self._permission_approvals is not None
                else None
            )
            if approval is not None and handle.reason is not None:
                return "cancelled" if handle.reason == "cancel" else "stopped"
            if approval is not None and approval.execution_id != execution.recovery_ref:
                raise PersistentAgentError("permission pause is not the continuation predecessor", code="CONFLICT")
            resume_confirmation = approval is not None and approval.reply is not None
            if resume_confirmation and self._sessions is not None:
                previous_fingerprint = await asyncio.to_thread(
                    self._sessions.runtime_fingerprint, record.namespace_id, record.request_id, approval.execution_id,
                )
                if (self._prepare_spec is not None and previous_fingerprint
                        and previous_fingerprint != context.execution.config_fingerprint):
                    # Core requires the original spec to resume an interaction. End this
                    # request before clearing the waiting scene so it cannot be replayed.
                    await asyncio.to_thread(self._sessions.finish_request, record.namespace_id,
                                            record.request_id, "scope_changed", now=self._clock())
                    try:
                        await discard_permission_confirmation(
                            sessions=self._sessions, windows=self._windows, sharing=self._group_sharing,
                            approvals=self._permission_approvals, record=record, approval=approval,
                        )
                    except Exception:
                        logger.exception("Confirmation cleanup will retry: request=%s", record.request_id)
                    return "scope_changed"
            if self._sessions is not None:
                await asyncio.to_thread(
                    self._sessions.bind_runtime_fingerprint, record.namespace_id, record.request_id,
                    execution.execution_id, context.execution.config_fingerprint,
                )
            event_stream = (
                core.resume_persistent_request(spec, context, approval.reply)
                if resume_confirmation
                else self._execute(spec, context, inputs)
            )
            async with aclosing(event_stream) as events:
                async for event in events:
                    if event.event_type in _TERMINAL:
                        terminal = event
            if approval is not None and terminal is not None:
                await asyncio.to_thread(self._permission_approvals.consume, approval.approval_id)
            if terminal is None:
                logger.warning(
                    "[JiuwenMate] execution ended without a terminal event: request=%s execution=%s",
                    record.request_id,
                    execution.execution_id,
                )
                await self._record_failure(record, execution, reason="missing_terminal", detail=None)
            return outcome_of(terminal)
        except Exception as exc:
            logger.warning(
                "[JiuwenMate] execution failed: request=%s execution=%s error=%s",
                record.request_id,
                execution.execution_id,
                exc,
            )
            await self._record_failure(
                record, execution, reason="error",
                detail=f"{type(exc).__name__}: {exc}",
                runtime_fingerprint=context.execution.config_fingerprint if context is not None else None,
            )
            return "failed"
        finally:
            self._queue.forget(record.namespace_id, execution.execution_id)
            try:
                await asyncio.to_thread(
                    self._budgets.settle_unreported, record.namespace_id, execution.execution_id, now=self._clock()
                )
            except Exception as exc:
                logger.warning(
                    "[JiuwenMate] unreported model calls not settled: execution=%s error_type=%s",
                    execution.execution_id,
                    type(exc).__name__,
                )

    async def _record_failure(
        self, record: RequestRecord, execution: ExecutionRecord, *, reason: str, detail: str | None,
        runtime_fingerprint: str | None = None,
    ) -> None:
        if self._sessions is None:
            return
        try:
            await asyncio.to_thread(
                self._sessions.record_execution_failure,
                record.namespace_id, record.request_id, execution.execution_id,
                reason=reason, detail=detail, now=self._clock(),
            )
        except Exception:
            logger.exception("[JiuwenMate] execution failure notice could not be persisted: request=%s",
                             record.request_id)
            return
        try:
            # A durable failure cannot be continued. Settle even when preflight
            # failed before the saved reply was loaded, or no terminal was yielded.
            if self._permission_approvals is not None:
                approval = await asyncio.to_thread(
                    self._permission_approvals.resume_reply, record.namespace_id, record.request_id,
                )
                if approval is not None:
                    await discard_permission_confirmation(
                        sessions=self._sessions, windows=self._windows, sharing=self._group_sharing,
                        approvals=self._permission_approvals, record=record, approval=approval,
                        runtime_fingerprint=runtime_fingerprint,
                    )
        except Exception:
            logger.exception("[JiuwenMate] confirmation cleanup will retry: request=%s",
                             record.request_id)
