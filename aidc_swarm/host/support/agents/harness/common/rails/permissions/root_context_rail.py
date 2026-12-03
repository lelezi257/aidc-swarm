# Copyright (c) Huawei Technologies Co., Ltd. 2026. All rights reserved.

"""Bind the compact root permission context inside OpenJiuwen callbacks."""
from __future__ import annotations
from typing import Any
ROOT_CONTEXT_FAILURE_ATTRIBUTE = "_jiuwenswarm_root_context_failure_v1"
_FAILURE_REASONS = frozenset(
    {
        "root_context_invalid",
        "root_context_missing",
        "root_context_session_mismatch",
        "root_context_command_unavailable",
        "root_context_resume_invalid",
        "root_context_ask_answer_invalid",
    }
)
def root_context_failure_from_context(ctx: Any) -> str | None:
    reason = getattr(ctx, ROOT_CONTEXT_FAILURE_ATTRIBUTE, None)
    return reason if reason in _FAILURE_REASONS else None
