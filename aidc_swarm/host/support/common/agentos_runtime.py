"""Trusted deployment context for AgentOS-only Runtime behavior."""
from __future__ import annotations
import os
RUNTIME_PROFILE_ENV = "JIUWENSWARM_RUNTIME_PROFILE"
def is_agentos_runtime() -> bool:
    return os.getenv(RUNTIME_PROFILE_ENV, "").strip().lower() == "agentos"
