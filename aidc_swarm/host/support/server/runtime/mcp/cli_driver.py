# Copyright (c) Huawei Technologies Co., Ltd. 2026. All rights reserved.

"""CLI driver.

Orchestrates the lifecycle of a CLI-based MCP per its ``cli.json`` manifest:
install the runtime, check the version, run the OAuth auth steps, poll auth
status, and logout (unauth).

Manifest variants supported:
  * feishu-style: ``auth`` is a list of steps, ``status.statusMatchJson`` is a
    dict (exact field match).
  * awesun-style: ``auth`` is a single object, ``statusMatch`` is a substring,
    ``authUrlDomain``/``authWaitForExit`` live at the top level.
"""
from __future__ import annotations
import platform
from dataclasses import dataclass, field
from typing import Any, Callable
def _platform_key() -> str:
    sysname = platform.system()
    if sysname == "Windows":
        return "win32"
    if sysname == "Darwin":
        return "darwin"
    if sysname == "Linux":
        return "linux"
    return sysname.lower()


def _pick_per_platform(spec: Any) -> str | None:
    if isinstance(spec, str):
        return spec
    if not isinstance(spec, dict):
        return None
    pk = _platform_key()
    val = spec.get(pk) or spec.get("linux") or spec.get("darwin") or spec.get("win32")
    return val if isinstance(val, str) else None


@dataclass
class CliManifest:
    runtime_type: str = ""
    runtime_version: str = ""
    init_cmd: str = ""
    version_cmd: str = ""
    min_version: str = ""
    auth_steps: list[dict[str, Any]] = field(default_factory=list)
    unauth_cmd: str = ""
    status_cmd: str = ""
    status_match: dict[str, str] = field(default_factory=dict)
    status_match_str: str = ""
    # cli.json top-level ``authSuppressBrowser`` (bool): when true, the CLI
    # binary opens the browser itself (e.g. dingtalk's ``dws auth login -y``);
    # when false/absent, the CLI only prints the URL and the frontend must open
    # it. Used to decide whether to surface auth_url to the frontend.
    auth_suppress_browser: bool = False

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "CliManifest":
        runtime = data.get("runtime") or {}
        ver_check = data.get("versionCheck") or {}
        init = data.get("init") or {}
        auth = data.get("auth") or []
        unauth = data.get("unAuth") or {}
        status = data.get("status") or {}
        top_domain = str(data.get("authUrlDomain", "")).strip()
        top_wait = bool(data.get("authWaitForExit", False))
        # auth: list (feishu multi-step) or single object (awesun).
        if isinstance(auth, dict):
            auth = [
                {
                    **auth,
                    "authUrlDomain": auth.get("authUrlDomain", top_domain),
                    "authWaitForExit": auth.get("authWaitForExit", top_wait)
                }
            ]
        auth_steps = [s for s in auth if isinstance(s, dict)]
        # status: {plat: cmd} map or plain string.
        status_cmd = _pick_per_platform(status) \
            if isinstance(status, dict) else \
                (str(status) if isinstance(status, str) else "")
        # match: feishu statusMatchJson (dict, top-level) or awesun
        # statusMatch (substring). statusMatchJson lives at the cli.json top
        # level (sibling of ``status``), not inside the ``status`` object.
        sm = data.get("statusMatch") or (status.get("statusMatch") if isinstance(status, dict) else None)
        status_match_str = str(sm) if isinstance(sm, str) and sm else ""
        status_match_json = data.get("statusMatchJson") or {}
        if not isinstance(status_match_json, dict):
            status_match_json = {}
        return cls(
            runtime_type=str(runtime.get("type", "")).strip(),
            runtime_version=str(runtime.get("version", "")).strip(),
            init_cmd=_pick_per_platform(init) or "",
            version_cmd=_pick_per_platform(ver_check.get("command")) or "",
            min_version=str(ver_check.get("minVersion", "")).strip(),
            auth_steps=auth_steps,
            unauth_cmd=_pick_per_platform(unauth) or "",
            status_cmd=status_cmd,
            status_match=status_match_json,
            status_match_str=status_match_str,
            auth_suppress_browser=bool(data.get("authSuppressBrowser", False)),
        )
