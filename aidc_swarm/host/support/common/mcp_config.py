# Copyright (c) Huawei Technologies Co., Ltd. 2026. All rights reserved.

"""Helpers for converting ``config.yaml`` MCP entries to runtime configs."""
from __future__ import annotations
import hashlib
import json
import re
import shutil
from typing import Any
from openjiuwen.core.foundation.tool import McpServerConfig
_PLACEHOLDER_RE = re.compile(r"\$\{(\w+)\}")
def _resolve_string(value: str, resolver) -> str:
    """Substitute ${VAR} in a string via the resolver; missing stays literal."""
    if not resolver or not isinstance(value, str):
        return value
    return _PLACEHOLDER_RE.sub(
        lambda m: resolver(m.group(1)) or m.group(0), value
    )


_NODE_PACKAGE_RUNNERS = frozenset({"npx", "npm"})
def resolve_node_package_runner(
    command: str, args: list[str]
) -> tuple[str, list[str]]:
    """Run npx/npm via corepack when the launcher is missing from PATH.

    Node-only images ship corepack without npm/npx; ``corepack npx ...`` still
    resolves the bundled npm launcher.
    """
    if command not in _NODE_PACKAGE_RUNNERS or shutil.which(command):
        return command, args
    if not shutil.which("corepack"):
        return command, args
    return "corepack", [command, *args]


def build_mcp_server_config(
    entry: dict[str, Any],
    *,
    server_id_scope: str | None = None,
    credential_resolver=None,
    resolve_node_launcher: bool = False,
) -> McpServerConfig | None:
    """Build a ``McpServerConfig`` from one ``mcp.servers`` entry.

    Args:
        entry: One config entry under ``mcp.servers``.
        server_id_scope: Optional scope used to derive a stable ``server_id``.
            When omitted, openjiuwen's default random id behavior is preserved.
        credential_resolver: Optional ``Callable[[str], str | None]`` for
            ``${VAR}`` placeholder resolution. When provided, placeholders in
            env/headers/url are replaced with real values at runtime — so
            config.yaml can store placeholders (no plaintext tokens) while the
            spawned stdio process / HTTP request gets real credentials.
            When None (default), placeholders stay literal (backward compat).
        resolve_node_launcher: Route a missing ``npx``/``npm`` through
            ``corepack``. Enable only for configs that are actually spawned.
    """
    name = str(entry.get("name", "")).strip()
    if not name:
        return None
    transport = str(entry.get("transport", "")).strip().lower()
    if transport not in {"stdio", "sse", "http", "streamable-http", "streamable_http"}:
        return None

    payload: dict[str, Any] = {
        "server_name": name,
        "client_type": transport,
    }
    explicit_server_id = str(entry.get("server_id", "") or "").strip()
    if explicit_server_id:
        payload["server_id"] = explicit_server_id

    if transport == "stdio":
        from aidc_swarm.host.support.common.windows_cli_paths import resolve_preserved_cli_path

        command = str(entry.get("command", "")).strip()
        if not command:
            return None
        command = resolve_preserved_cli_path(command) or command
        args: list[str] = []
        if isinstance(entry.get("args"), list):
            # resolve ${VAR} placeholders via credential_resolver (same as env
            # below): stdio MCPs like ssh-mcp-server pass --host ${SSH_HOST}
            # in args, and the spawned process gets argv literally (no shell
            # expansion), so placeholders must be substituted here.
            args = [
                resolve_preserved_cli_path(_resolve_string(str(item), credential_resolver))
                for item in entry["args"]
            ]
        # Default args to [] so a bare command (no args) still spawns cleanly.
        if resolve_node_launcher:
            command, args = resolve_node_package_runner(command, args)
        params: dict[str, Any] = {"command": command, "args": args}
        cwd = entry.get("cwd")
        if isinstance(cwd, str) and cwd.strip():
            params["cwd"] = resolve_preserved_cli_path(cwd.strip(), directory=True)
        env = entry.get("env")
        if isinstance(env, dict):
            # resolve ${VAR} placeholders via credential_resolver
            params["env"] = {str(k): _resolve_string(str(v), credential_resolver) for k, v in env.items()}
        timeout_s = entry.get("timeout_s")
        if isinstance(timeout_s, (int, float)) and int(timeout_s) > 0:
            params["timeout_s"] = int(timeout_s)
        payload["server_path"] = f"stdio://{name}"
        payload["params"] = params
    else:
        url = str(entry.get("url", "")).strip()
        if not url:
            return None
        # resolve ${VAR} in url (e.g. gildata ?token=${GILDATA_TOKEN})
        payload["server_path"] = _resolve_string(url, credential_resolver)
        params: dict[str, Any] = {}
        headers = entry.get("headers")
        if isinstance(headers, dict):
            # openjiuwen's SseClient / StreamableHttpClient read auth_headers
            # (NOT params.headers) — resolved headers MUST populate
            # auth_headers or the remote MCP gets no Authorization and
            # silently returns 0 tools. auth_query_params stays empty;
            # query tokens in the url are resolved via _resolve_string above.
            payload["auth_headers"] = {
                str(k): _resolve_string(str(v), credential_resolver)
                for k, v in headers.items()
            }
        timeout_s = entry.get("timeout_s")
        if isinstance(timeout_s, (int, float)) and int(timeout_s) > 0:
            params["timeout_s"] = int(timeout_s)
        if params:
            payload["params"] = params

    if server_id_scope and "server_id" not in payload:
        payload["server_id"] = _stable_mcp_server_id(server_id_scope, name, payload)

    return McpServerConfig(**payload)


def _stable_mcp_server_id(scope: str, name: str, payload: dict[str, Any]) -> str:
    stable_payload = {
        key: value
        for key, value in payload.items()
        if key != "server_id"
    }
    raw = json.dumps(
        {"scope": scope, "payload": stable_payload},
        sort_keys=True,
        separators=(",", ":"),
        default=str,
    )
    digest = hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]
    safe_scope = _safe_id_part(scope, default="scope")
    safe_name = _safe_id_part(name, default="server")
    return f"mcp_{safe_scope}_{safe_name}_{digest}"


def _safe_id_part(value: str, *, default: str) -> str:
    normalized = re.sub(r"[^A-Za-z0-9_]+", "_", value).strip("_").lower()
    return (normalized or default)[:48]
