# Copyright (c) Huawei Technologies Co., Ltd. 2026. All rights reserved.

"""Path management for JiuWenSwarm.

根目录见 ``JIUWENSWARM_DATA_DIR``（默认 ``~/.jiuwenswarm``；可由环境变量 ``JIUWENSWARM_DATA_DIR`` 指定绝对路径）。

Runtime layout:
- <root>/config/config.yaml
- <root>/config/.env
- <root>/agent/home
- <root>/agent/workspace（DeepAgent 标准工作空间）
  - memory/
  - skills/
  - todo/
  - messages/
  - agents/
  - AGENT.md
  - IDENTITY.md
  - SOUL.md
  - USER.md
- <root>/agent/sessions
- <root>/agent/workspace/agent-data.json
- <root>/agent/.checkpoint
- <root>/agent/.logs（channel.log / agent_server.log / full.log；gateway.log 默认同目录，
  可通过环境变量 AGENTOS_GATEWAY_LOG_DIR 指定独立目录，如 Linux 部署的 /var/log/agentos）

内置模板位于包内 ``jiuwenswarm/resources/``（含 ``agent/`` 下各技能模板以及 ``skills_state.json``）。
"""
import hashlib
import json
import os
import sys
import uuid
from pathlib import Path
from typing import Any, Literal, Optional
import logging
from ruamel.yaml import YAML
from ruamel.yaml.error import YAMLError
_user_home: Path | None = None
_workspace_base_dir: Path | None = None
def get_user_home() -> Path:
    """Get the current user home directory.

    Priority:
    1. Cached value (if already set via set_user_home or previous call)
    2. JIUWENSWARM_HOME environment variable
    3. System default Path.home()
    """
    global _user_home
    if _user_home is not None:
        return _user_home
    env_home = os.getenv("JIUWENSWARM_HOME")
    if env_home:
        _user_home = Path(env_home)
        return _user_home
    _user_home = Path.home()
    return _user_home


def get_user_workspace_dir() -> Path:
    """Resolve the workspace for this process, including existing site deployments."""
    location = os.getenv("AIDC_DATA_DIR") or os.getenv("JIUWENSWARM_DATA_DIR")
    return Path(location).expanduser() if location else get_user_home() / ".aidc-swarm"


_config_dir: Path | None = None
_workspace_dir: Path | None = None
_initialized: bool = False
def _find_source_root() -> Path:
    """Find the repository root in development mode (contains jiuwenswarm/ package)."""
    current = Path(__file__).resolve().parent.parent
    jw_pkg = current / "jiuwenswarm"
    if (jw_pkg / "resources" / "agent").exists():
        return current
    parent = current.parent
    jw_pkg2 = parent / "jiuwenswarm"
    if (jw_pkg2 / "resources" / "agent").exists():
        return parent
    return current


def _find_package_root() -> Path | None:
    """Best-effort detection of the jiuwenswarm package root.

    In package mode (whl), __file__ is at site-packages/jiuwenswarm/common/utils.py,
    so parent.parent is site-packages/jiuwenswarm/.
    In editable / source mode, __file__ is at <project>/jiuwenswarm/common/utils.py,
    so parent.parent is <project>/jiuwenswarm/.
    """
    current = Path(__file__).resolve().parent.parent
    jw_pkg = current / "jiuwenswarm"
    if (jw_pkg / "resources").exists():
        return current
    return current


def _resolve_preferred_language(
    config_yaml_dest: Path, explicit: Optional[str]
) -> str:
    """确定初始化使用的语言：显式参数优先，否则读已复制的 config，默认 zh。"""
    if explicit is not None:
        lang = str(explicit).strip().lower()
        return lang if lang in ("zh", "en") else "zh"
    if config_yaml_dest.exists():
        try:
            rt = YAML()
            with open(config_yaml_dest, "r", encoding="utf-8") as f:
                data = rt.load(f) or {}
            lang = str(data.get("preferred_language") or "zh").strip().lower()
            if lang in ("zh", "en"):
                return lang
        except Exception as e:
            logger.error(f"Failed to load config.yaml: {e}")
    return "zh"


def _uses_jiuwen_memory(config_path: Path) -> bool:
    """Read the builtin memory provider during workspace bootstrap."""
    if not config_path.is_file():
        return False
    try:
        with config_path.open(encoding="utf-8") as config_file:
            config = YAML(typ="safe").load(config_file) or {}
        return str(config["memory"]["builtin"]["provider"]).strip() == "jiuwen"
    except (KeyError, TypeError, ValueError, OSError, YAMLError):
        return False


def _read_previous_external_cli_state(config_path: Path) -> dict[str, Any]:
    """读取 config.yaml 里用户的三方 agent 配置。

    返回 external_cli_agents 列表、路径历史与 external_transport 节点。
    文件缺失（全新数据目录）返回不含 agent 的空态；**读取/解析失败抛异常**，
    由调用方区分"读取失败"与"确认无启用 agent"——旁路刷新不得把读取失败
    当成空态覆盖唯一的恢复备份（!10406 第五轮检视）。
    """
    if not config_path.exists():
        return {"agents": [], "histories": {}, "transport": None}
    import yaml

    with config_path.open("r", encoding="utf-8") as handle:
        data = yaml.safe_load(handle) or {}
    team = ((data.get("modes") or {}).get("team") or {}).get("jiuwen_team") or {}
    agents = team.get("external_cli_agents")
    histories = team.get("external_cli_path_histories")
    if not isinstance(agents, list) or not agents:
        return {"agents": [], "histories": {}, "transport": team.get("external_transport")}
    return {
        "agents": agents,
        "histories": histories if isinstance(histories, dict) else {},
        "transport": team.get("external_transport"),
    }


def external_cli_state_sidecar_path(workspace_dir: Path) -> Path:
    """三方 agent 启用状态的旁路文件路径（位于 .jiuwenswarm 数据目录之外）。

    数据目录被整体删除（重装/重置）后 config.yaml 不复存在，启用态无处
    保留；旁路文件落在用户级应用数据目录，重装不会清除，init 时用于恢复
    三方 agent 的启用配置。文件名按 workspace_dir 的摘要区分——项目支持
    多工作区/多实例（JIUWENSWARM_DATA_DIR），旁路不能互相串台。
    """
    try:
        from aidc_swarm.host.support.common._build_config import DISPLAY_NAME
    except Exception:  # noqa: BLE001
        DISPLAY_NAME = "WorkSwarm"
    if workspace_dir is None:
        workspace_dir = get_user_workspace_dir()
    identity = hashlib.sha1(str(Path(workspace_dir).resolve()).encode("utf-8")).hexdigest()[:10]
    if os.name == "nt":
        local_app_data = Path(os.environ.get("LOCALAPPDATA") or (Path.home() / "AppData" / "Local"))
        return local_app_data / DISPLAY_NAME / f"external_cli_state-{identity}.json"
    if sys.platform == "darwin":
        return Path.home() / "Library" / "Application Support" / DISPLAY_NAME / f"external_cli_state-{identity}.json"
    return Path.home() / ".config" / DISPLAY_NAME / f"external_cli_state-{identity}.json"


def refresh_external_cli_state_sidecar(config_path: Path, workspace_dir: Path) -> None:
    """把 config.yaml 里的三方 agent 配置镜像到数据目录之外的旁路文件。

    配置里没有启用中的 agent 时写入空态，init 依据空态不做恢复。
    **读取失败与空态语义不同**：读取/解析失败时跳过刷新并保留既有旁路，
    避免瞬时读失败把唯一的恢复备份覆盖成空态（!10406 第五轮检视）；旁路
    本身用临时文件 + os.replace 原子写回，避免写一半截断恢复数据。
    """
    try:
        state = _read_previous_external_cli_state(config_path)
    except Exception as exc:  # noqa: BLE001
        logger.warning(f"读取三方 agent 配置失败，跳过旁路刷新（保留既有旁路）: {exc}")
        return
    payload = state or {"agents": [], "histories": {}, "transport": None}
    sidecar = external_cli_state_sidecar_path(workspace_dir)
    sidecar.parent.mkdir(parents=True, exist_ok=True)
    tmp = sidecar.with_name(f"{sidecar.stem}.{uuid.uuid4().hex}.tmp")
    try:
        with tmp.open("w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False)
        os.replace(tmp, sidecar)
    except BaseException:
        try:
            tmp.unlink()
        except FileNotFoundError:
            pass
        raise


def _resolve_paths() -> None:
    """Resolve and cache all paths."""
    global _initialized, _config_dir, _workspace_dir, _root_dir

    if _initialized:
        return

    workspace_dir = get_user_workspace_dir()

    # 优先使用已初始化的用户工作区 (~/.jiuwenswarm)，
    # 保证源码运行与安装包运行后的读写路径完全一致。
    user_config_dir = workspace_dir / "config"
    user_workspace_dir = workspace_dir / "agent" / "workspace"
    if user_config_dir.exists():
        _root_dir = workspace_dir
        _config_dir = user_config_dir
        _workspace_dir = user_workspace_dir
    else:
        # 尚未初始化 ~/.jiuwenswarm：从包内 resources 直读配置，工作区指向包内 agent/workspace
        package_root = _find_package_root()
        if package_root and (package_root / "resources" / "config.yaml").exists():
            res = package_root / "resources"
            _root_dir = package_root.parent
            _config_dir = res
            _workspace_dir = res / "agent" / "workspace"
            _workspace_dir.mkdir(parents=True, exist_ok=True)
        else:
            source_root = _find_source_root()
            pkg = source_root / "jiuwenswarm"
            res = pkg / "resources"
            _root_dir = source_root
            _config_dir = res if (res / "config.yaml").exists() else source_root / "config"
            _workspace_dir = res / "agent" / "workspace"
            _workspace_dir.mkdir(parents=True, exist_ok=True)

    _initialized = True


def get_config_dir() -> Path:
    """Get the config directory path."""
    _resolve_paths()
    return _config_dir


def get_agent_workspace_dir(tenant_key: str | None = None) -> Path:
    """Get the agent workspace directory path.

    This is the DeepAgent standard workspace directory under the agent root.
    It contains standard nodes like skills, memory, todo, messages, etc.

    - 个人版: ``~/.jiuwenswarm/agent/workspace``
    - 企业版: ``~/.jiuwenswarm/workspace_{tenant_key}/agent/workspace``

    ``tenant_key`` 可选：显式传入时按该租户解析；未传时优先读
    ``TenantContext`` 绑定路径，再兜底 ``get_agent_root_dir() / "workspace"``。
    """
    if tenant_key is None:
        try:
            from aidc_swarm.host.support.enterprise.tenant.tenant_context import TenantContext

            bound = TenantContext.current_agent_workspace_root()
            if bound is not None:
                return bound
        except ImportError:
            logger.debug(
                "tenant_context unavailable for workspace bind", exc_info=True
            )
    return get_agent_root_dir(tenant_key) / "workspace"


def get_agent_root_dir(tenant_key: str | None = None) -> Path:
    """Get the agent root directory path.

    - 个人版: ``~/.jiuwenswarm/agent/``
    - 企业版: ``~/.jiuwenswarm/workspace_{tenant_key}/agent/``

    ``tenant_key`` 可选：显式传入时按该租户解析；未传时优先读
    ``TenantContext`` 绑定路径，再兜底 ``get_multi_tenant_user_workspace_dir()``
    （个人版即 ``get_user_workspace_dir()``，企业版未绑定则为 default 三元组）。
    """
    if tenant_key is None:
        try:
            from aidc_swarm.host.support.enterprise.tenant.tenant_context import TenantContext

            bound = TenantContext.current_agent_root()
            if bound is not None:
                return bound
        except ImportError:
            logger.debug(
                "tenant_context unavailable for agent root bind", exc_info=True
            )
    return get_multi_tenant_user_workspace_dir(tenant_key) / "agent"


def get_config_file() -> Path:
    """Get the config.yaml file path."""
    return get_config_dir() / "config.yaml"


from aidc_swarm.host.support.enterprise.tenant.tenant_paths import (  # noqa: E402
    build_tenant_key,
    get_agent_root_relative_dir,
    get_agent_sessions_relative_dir,
    get_agent_workspace_relative_dir,
    get_multi_tenant_user_workspace_dir,
    normalize_tenant_key_part,
    seed_tenant_agent_workspace,
)
logger = logging.getLogger(__name__)
