"""Validation for the model catalog and model-group request patches."""
from __future__ import annotations
from typing import Any
from urllib.parse import urlparse
PLACEHOLDER_API_BASES = frozenset({"https://example.com/compatible-mode/v1"})
EXAMPLE_DOMAINS = frozenset({"example.com", "example.org", "example.net"})
PLACEHOLDER_MODEL_NAMES = frozenset({"your-model-name"})
PLACEHOLDER_API_KEYS = frozenset({"sk-xxxxxxxxx"})
def is_placeholder_api_base(api_base: str) -> bool:
    value = str(api_base or "").strip()
    if not value:
        return False
    if value in PLACEHOLDER_API_BASES:
        return True
    try:
        host = urlparse(value).hostname or ""
    except Exception:
        return False
    return bool(host) and any(host == domain or host.endswith(f".{domain}") for domain in EXAMPLE_DOMAINS)


def is_placeholder_model_entry(mcc: dict | None) -> bool:
    mcc = mcc or {}
    return (
        is_placeholder_api_base(str(mcc.get("api_base", "") or "").strip())
        or str(mcc.get("model_name", "") or "").strip() in PLACEHOLDER_MODEL_NAMES
        or str(mcc.get("api_key", "") or "").strip() in PLACEHOLDER_API_KEYS
    )


def model_client_config_view(mcc: Any) -> dict[str, Any]:
    if isinstance(mcc, dict):
        return {key: mcc.get(key, "") or "" for key in ("api_base", "api_key", "model_name")}
    return {key: getattr(mcc, key, None) or "" for key in ("api_base", "api_key", "model_name")}
