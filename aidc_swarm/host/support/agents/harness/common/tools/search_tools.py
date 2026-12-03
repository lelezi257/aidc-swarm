# Copyright (c) Huawei Technologies Co., Ltd. 2025. All rights reserved.

"""Neutral structured search providers and result renderers.

This module does not register tools or depend on permission infrastructure.
Host integrations own tool registration and optional provenance handling.
"""
from __future__ import annotations
DEFAULT_SEARCH_MAX_RESULTS = 8
MIN_SEARCH_MAX_RESULTS = 1
MAX_SEARCH_MAX_RESULTS = 20
def normalize_search_max_results(value: int) -> int:
    """Clamp a search result count to the shared neutral search contract."""

    return max(MIN_SEARCH_MAX_RESULTS, min(value, MAX_SEARCH_MAX_RESULTS))
