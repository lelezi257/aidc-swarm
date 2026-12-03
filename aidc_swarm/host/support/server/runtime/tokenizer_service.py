# Copyright (c) Huawei Technologies Co., Ltd. 2026. All rights reserved.

from __future__ import annotations
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from aidc_swarm.host.support.common.utils import get_user_workspace_dir
_DEFAULT_CACHE_DIR = Path("tokenizers")
_MODEL_VARIANT_SEPARATORS = frozenset({"_", "-", ":", "."})
@dataclass(frozen=True)
class _DefaultTokenizerRepository:
    """Built-in tokenizer repository and its single family fallback."""

    base: str
    tokenizer_id: str
    engine: str = "tokenizers"
    fallback: tuple[str, str, str] | None = None


_DEFAULT_TOKENIZER_REPOSITORIES: tuple[_DefaultTokenizerRepository, ...] = (
    _DefaultTokenizerRepository(
        "glm-5.2",
        "zai-org/GLM-5.2",
        fallback=("glm-5", "zai-org/GLM-5", "tokenizers"),
    ),
    _DefaultTokenizerRepository(
        "glm-5.1",
        "zai-org/GLM-5.1",
        fallback=("glm-5", "zai-org/GLM-5", "tokenizers"),
    ),
    _DefaultTokenizerRepository("glm-5", "zai-org/GLM-5"),
    _DefaultTokenizerRepository(
        "zai-org/glm-5.2",
        "zai-org/GLM-5.2",
        fallback=("glm-5", "zai-org/GLM-5", "tokenizers"),
    ),
    _DefaultTokenizerRepository(
        "zai-org/glm-5.1",
        "zai-org/GLM-5.1",
        fallback=("glm-5", "zai-org/GLM-5", "tokenizers"),
    ),
    _DefaultTokenizerRepository("zai-org/glm-5", "zai-org/GLM-5"),
    _DefaultTokenizerRepository(
        "deepseek-v4-pro",
        "deepseek-ai/DeepSeek-V4-Pro",
        fallback=(
            "deepseek-v4-flash",
            "deepseek-ai/DeepSeek-V4-Flash",
            "tokenizers",
        ),
    ),
    _DefaultTokenizerRepository(
        "deepseek-v4-flash",
        "deepseek-ai/DeepSeek-V4-Flash",
    ),
    # ``deepseek-flash`` is the API name, not a delimited variant of
    # ``deepseek-v4-flash``. An exact entry is required because a family match
    # is not a trusted token count.
    _DefaultTokenizerRepository(
        "deepseek-flash",
        "deepseek-ai/DeepSeek-V4-Flash",
    ),
    _DefaultTokenizerRepository(
        "deepseek-ai/deepseek-v4-pro",
        "deepseek-ai/DeepSeek-V4-Pro",
        fallback=(
            "deepseek-v4-flash",
            "deepseek-ai/DeepSeek-V4-Flash",
            "tokenizers",
        ),
    ),
    _DefaultTokenizerRepository(
        "deepseek-ai/deepseek-v4-flash",
        "deepseek-ai/DeepSeek-V4-Flash",
    ),
    _DefaultTokenizerRepository(
        "qwen/qwen3.8-27b",
        "Qwen/Qwen3.8-27B",
        fallback=("qwen3-8b", "Qwen/Qwen3-8B", "tokenizers"),
    ),
    _DefaultTokenizerRepository(
        "qwen/qwen3-8b",
        "Qwen/Qwen3-8B",
    ),
    _DefaultTokenizerRepository(
        "qwen3.8",
        "Qwen/Qwen3.8-27B",
        fallback=("qwen3-8b", "Qwen/Qwen3-8B", "tokenizers"),
    ),
    # Kimi publishes model-native ``tiktoken.model`` files. Each configured
    # version is attempted first; the family uses one fixed K2.7 fallback and
    # never walks a version-by-version fallback chain.
    _DefaultTokenizerRepository(
        "moonshotai/kimi-k2.7-code",
        "moonshotai/Kimi-K2.7-Code",
        engine="tiktoken",
    ),
    _DefaultTokenizerRepository(
        "kimi-k2.7-code",
        "moonshotai/Kimi-K2.7-Code",
        engine="tiktoken",
    ),
    _DefaultTokenizerRepository(
        "moonshotai/kimi-k2.7",
        "moonshotai/Kimi-K2.7-Code",
        engine="tiktoken",
    ),
    _DefaultTokenizerRepository(
        "kimi-k2.7",
        "moonshotai/Kimi-K2.7-Code",
        engine="tiktoken",
    ),
    _DefaultTokenizerRepository(
        "moonshotai/kimi-k2.6",
        "moonshotai/Kimi-K2.6",
        engine="tiktoken",
        fallback=("kimi-k2.7", "moonshotai/Kimi-K2.7-Code", "tiktoken"),
    ),
    _DefaultTokenizerRepository(
        "kimi-k2.6",
        "moonshotai/Kimi-K2.6",
        engine="tiktoken",
        fallback=("kimi-k2.7", "moonshotai/Kimi-K2.7-Code", "tiktoken"),
    ),
    _DefaultTokenizerRepository(
        "moonshotai/kimi-k2.5",
        "moonshotai/Kimi-K2.5",
        engine="tiktoken",
        fallback=("kimi-k2.7", "moonshotai/Kimi-K2.7-Code", "tiktoken"),
    ),
    _DefaultTokenizerRepository(
        "kimi-k2.5",
        "moonshotai/Kimi-K2.5",
        engine="tiktoken",
        fallback=("kimi-k2.7", "moonshotai/Kimi-K2.7-Code", "tiktoken"),
    ),
    _DefaultTokenizerRepository(
        "moonshotai/kimi-k2-instruct",
        "moonshotai/Kimi-K2-Instruct",
        engine="tiktoken",
        fallback=("kimi-k2.7", "moonshotai/Kimi-K2.7-Code", "tiktoken"),
    ),
    _DefaultTokenizerRepository(
        "kimi-k2-instruct",
        "moonshotai/Kimi-K2-Instruct",
        engine="tiktoken",
        fallback=("kimi-k2.7", "moonshotai/Kimi-K2.7-Code", "tiktoken"),
    ),
    _DefaultTokenizerRepository(
        "moonshotai/kimi-k2",
        "moonshotai/Kimi-K2-Instruct",
        engine="tiktoken",
        fallback=("kimi-k2.7", "moonshotai/Kimi-K2.7-Code", "tiktoken"),
    ),
    _DefaultTokenizerRepository(
        "kimi-k2",
        "moonshotai/Kimi-K2-Instruct",
        engine="tiktoken",
        fallback=("kimi-k2.7", "moonshotai/Kimi-K2.7-Code", "tiktoken"),
    ),
    _DefaultTokenizerRepository(
        "moonshotai/kimi-k3",
        "moonshotai/Kimi-K3",
        engine="tiktoken",
        fallback=("kimi-k2.7", "moonshotai/Kimi-K2.7-Code", "tiktoken"),
    ),
    _DefaultTokenizerRepository(
        "kimi-k3",
        "moonshotai/Kimi-K3",
        engine="tiktoken",
        fallback=("kimi-k2.7", "moonshotai/Kimi-K2.7-Code", "tiktoken"),
    ),
)
def _context_engine_config(config: dict[str, Any]) -> dict[str, Any]:
    """Return the nested context-engine configuration when it is present."""
    react = config.get("react") if isinstance(config, dict) else None
    if not isinstance(react, dict):
        return {}
    context_config = react.get("context_engine_config")
    return context_config if isinstance(context_config, dict) else {}


def _model_variant_match(base: str, requested: str) -> bool:
    """Match a delimited model variant without matching arbitrary substrings."""
    return (
        bool(base)
        and requested != base
        and requested.startswith(base)
        and len(requested) > len(base)
        and requested[len(base)] in _MODEL_VARIANT_SEPARATORS
    )


def _default_tokenizer_spec(*, provider: str, model: str) -> dict[str, Any] | None:
    """Infer a trusted tokenizer source for known models or repo-shaped IDs.

    The configured API model name remains the source of truth for selecting the
    model client. This helper only supplies a tokenizer artifact identity when
    it is deterministic: a known vendor model family or an explicit
    ``org/model`` repository-shaped name. Arbitrary aliases are left unresolved.
    """
    normalized_model = model.strip().casefold()
    if not normalized_model:
        return None

    candidates: list[tuple[int, _DefaultTokenizerRepository]] = []
    for repository in _DEFAULT_TOKENIZER_REPOSITORIES:
        if normalized_model == repository.base or _model_variant_match(
            repository.base, normalized_model
        ):
            candidates.append((len(repository.base), repository))
    if candidates:
        _, repository = max(candidates, key=lambda item: item[0])
        spec: dict[str, Any] = {
            "provider": provider,
            "model": repository.base,
            "id": repository.tokenizer_id,
            "source": "huggingface",
        }
        if repository.engine != "auto":
            spec["engine"] = repository.engine
        if repository.fallback is not None:
            fallback_model, fallback_id, fallback_engine = repository.fallback
            spec["compatible_fallbacks"] = [
                {
                    "model": fallback_model,
                    "id": fallback_id,
                    "source": "huggingface",
                    "engine": fallback_engine,
                }
            ]
        return spec

    # A slash-delimited model name is already in the canonical repository form.
    # Keep this inference limited to HuggingFace-compatible IDs; plain aliases
    # such as ``glm-5.2`` must use the controlled mapping above.
    if "/" in model and not model.startswith(("/", "./", "../")):
        return {
            "provider": provider,
            "model": model,
            "id": model,
            "source": "huggingface",
        }
    return None


def resolve_tokenizer_cache_dir(config: dict[str, Any] | None = None) -> Path:
    """Resolve the single cache directory shared by Swarm and agent-core.

    A configured relative path is rooted in the JiuwenSwarm data directory;
    an unset value defaults to ``~/.jiuwenswarm/tokenizers`` (or the
    directory selected by ``JIUWENSWARM_DATA_DIR``).
    """
    effective_config = config if isinstance(config, dict) else {}
    context_config = _context_engine_config(effective_config)
    raw_dir = context_config.get("tokenizer_cache_dir")
    if raw_dir in (None, ""):
        raw_dir = os.getenv("JIUWENSWARM_TOKENIZER_CACHE_DIR")

    if raw_dir in (None, ""):
        return get_user_workspace_dir() / _DEFAULT_CACHE_DIR

    path = Path(str(raw_dir)).expanduser()
    if not path.is_absolute():
        path = get_user_workspace_dir() / path
    return path
