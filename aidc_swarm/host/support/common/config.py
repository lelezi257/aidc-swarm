# Copyright (c) Huawei Technologies Co., Ltd. 2025-2026. All rights reserved.
"""Read-only compatibility view for optional host integrations."""
from aidc_swarm.host.policy import permission_rules


def get_config():
    return {"permissions": permission_rules()}


def get_default_models(config=None):
    # The composition root injects a tenant-specific versioned model repository.
    return (config or {}).get("models", [])
