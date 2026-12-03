# Copyright (c) Huawei Technologies Co., Ltd. 2026. All rights reserved.

"""In-memory model connection scope, independent of Channels and persistence."""
from __future__ import annotations
from contextvars import ContextVar
from copy import deepcopy
from typing import Any
_MODEL_ENTRY: ContextVar[dict[str, Any] | None] = ContextVar(
    "runtime_model_entry", default=None
)
def apply_runtime_model_config(config: dict[str, Any]) -> dict[str, Any]:
    """Overlay a parsed read without changing the parse cache or disk config."""
    entry = _MODEL_ENTRY.get()
    if entry is None:
        return config
    result = dict(config)
    # A scoped connection is authoritative, including for child Agents.
    # Default groups and AgentOS fallback entries must not reroute it.
    # Keep independent multimodal connections and future model settings. Copy
    # the section so scoped reads cannot mutate the shared parsed config.
    models = deepcopy(config.get("models") or {})
    models.update(defaults=[deepcopy(entry)], groups=[], agentos=[])
    result["models"] = models
    return result
