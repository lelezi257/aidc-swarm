"""Auto-permission wrapper around the OpenJiuwen permission rail."""

from __future__ import annotations

from openjiuwen.core.single_agent.rail.base import AgentRail

from aidc_swarm.host.support.agents.harness.common.rails.permissions._auto_permission.artifact_authorization import (
    AutoPermissionArtifactAuthorizationMixin,
)
from aidc_swarm.host.support.agents.harness.common.rails.permissions._auto_permission.artifact_tracking_capture import (
    AutoPermissionArtifactCaptureMixin,
)
from aidc_swarm.host.support.agents.harness.common.rails.permissions._auto_permission.before_tool import (
    AutoPermissionBeforeToolMixin,
)
from aidc_swarm.host.support.agents.harness.common.rails.permissions._auto_permission.manual_authorization import (
    AutoPermissionManualAuthorizationMixin,
)
from aidc_swarm.host.support.agents.harness.common.rails.permissions._auto_permission.deny_response import (
    AutoPermissionDenyResponseMixin,
)
from aidc_swarm.host.support.agents.harness.common.rails.permissions._auto_permission.deterministic import (
    AutoPermissionDeterministicMixin,
)
from aidc_swarm.host.support.agents.harness.common.rails.permissions._auto_permission.domain_grant_audit import (
    AutoPermissionDomainGrantAuditMixin,
)
from aidc_swarm.host.support.agents.harness.common.rails.permissions._auto_permission.lifecycle import (
    AutoPermissionLifecycleMixin,
)
from aidc_swarm.host.support.agents.harness.common.rails.permissions._auto_permission.models import (
    ToolInvocation,
)
from aidc_swarm.host.support.agents.harness.common.rails.permissions._auto_permission.reviewer_execution import (
    AutoPermissionReviewerExecutionMixin,
)
from aidc_swarm.host.support.agents.harness.common.rails.permissions._auto_permission.reviewer_metadata import (
    _reviewer_action_summary,
    _reviewer_ui_metadata,
)
from aidc_swarm.host.support.agents.harness.common.rails.permissions._auto_permission.reviewer_override_consume import (
    AutoPermissionReviewerOverrideConsumeMixin,
)
from aidc_swarm.host.support.agents.harness.common.rails.permissions._auto_permission.reviewer_override_gate import (
    AutoPermissionReviewerOverrideGateMixin,
)
from aidc_swarm.host.support.agents.harness.common.rails.permissions._auto_permission.runtime_bridge import (
    AutoPermissionRuntimeBridgeMixin,
)


class AutoPermissionInterruptRail(
    AutoPermissionLifecycleMixin,
    AutoPermissionBeforeToolMixin,
    AutoPermissionArtifactCaptureMixin,
    AutoPermissionReviewerOverrideConsumeMixin,
    AutoPermissionReviewerOverrideGateMixin,
    AutoPermissionReviewerExecutionMixin,
    AutoPermissionDeterministicMixin,
    AutoPermissionArtifactAuthorizationMixin,
    AutoPermissionDenyResponseMixin,
    AutoPermissionManualAuthorizationMixin,
    AutoPermissionDomainGrantAuditMixin,
    AutoPermissionRuntimeBridgeMixin,
    AgentRail,
):
    """JiuwenSwarm-owned auto-permission guard around a base permission rail."""


__all__ = [
    "AutoPermissionInterruptRail",
    "ToolInvocation",
    "_reviewer_action_summary",
    "_reviewer_ui_metadata",
]
