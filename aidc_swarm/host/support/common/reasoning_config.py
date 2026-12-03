# coding: utf-8
from __future__ import annotations
from typing import Any, Literal
from urllib.parse import urlparse
ReasoningLevel = Literal["off", "on", "minimal", "low", "medium", "high", "xhigh", "max"]
def _parse_api_base(api_base: str | None):
    value = str(api_base or "").strip()
    if value and "://" not in value:
        value = f"https://{value}"
    return urlparse(value)


SAMPLING_OVERRIDE_RULES: dict[str, dict[str, float]] = {
    "api.moonshot.cn": {"temperature": 1.0, "top_p": 0.95},
    "api.kimi.com": {"temperature": 1.0, "top_p": 0.95},
}
def resolve_sampling_override(
    api_base: str | None,
    model_name: str | None = None,
) -> dict[str, float] | None:
    """Return the required sampling parameters for Kimi endpoints/models."""
    host = (_parse_api_base(api_base).hostname or "").lower()
    normalized_model = str(model_name or "").strip().lower().rsplit("/", 1)[-1]
    if host in SAMPLING_OVERRIDE_RULES or normalized_model.startswith("kimi-"):
        return {"temperature": 1.0, "top_p": 0.95}
    return None


def normalize_reasoning_level(raw: Any) -> ReasoningLevel | None:
    if raw is None:
        return None

    key = str(raw).strip().lower()
    if key == "":
        return None
    if key in {"off", "none", "false", "disable", "disabled"}:
        return "off"
    if key in {"on", "true", "enable", "enabled"}:
        return "on"
    if key in {"minimum", "minimal"}:
        return "minimal"
    if key == "low":
        return "low"
    if key in {"medium", "med", "mid"}:
        return "medium"
    if key == "high":
        return "high"
    if key in {"xhigh", "extra_high"}:
        return "xhigh"
    if key in {"max", "maximum", "ultra"}:
        return "max"
    return None


def reasoning_config_for_level(level: ReasoningLevel) -> dict[str, str]:
    """Convert the UI compatibility field into core's provider-neutral config."""
    if level == "off":
        return {"mode": "disabled"}
    if level == "on":
        return {"mode": "enabled"}
    return {"mode": "enabled", "effort": level}
