"""ADX SDK adapter for a site-managed sandbox. The MCP process holds the tenant credential."""
import os
from contextlib import closing
from pathlib import Path

from adx_environment import ConnectionConfig, Environment
from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

server = FastMCP("ADX sandbox")
environment = os.environ["AIDC_ADX_ENVIRONMENT"]
connection = ConnectionConfig(server_address=os.environ["AIDC_ADX_ADDRESS"],
                              token=Path(os.environ["AIDC_ADX_TOKEN_FILE"]).read_text().strip(), verify_tls=True)


def sandbox(environment_id: str):
    if environment_id != environment:
        raise PermissionError("Sandbox is outside this connector's grant")
    return closing(Environment.from_id(environment_id, connection=connection))


@server.tool()
def command_run(environment_id: str, command: str, command_id: str, timeout_seconds: int = 30, background_receipt: bool = False) -> dict:
    """Run the approved site command in the assigned ADX environment."""
    if not 1 <= timeout_seconds <= 300:
        raise ValueError("Site command timeout must be between 1 and 300 seconds")
    with sandbox(environment_id) as target:
        handle = target.commands.run(command, background=True, command_id=command_id, timeout=timeout_seconds)
        if background_receipt:
            status = handle.poll().value
            if status in {"PENDING", "RUNNING"}:
                return {"environment_id": target.id, "command_id": handle.id, "status": status}
        result = handle.wait(timeout=min(timeout_seconds + 5, 45))
        return report(target.id, command_id, result)


def report(environment_id, command_id, result):
    return {"environment_id": environment_id, "command_id": command_id, "exit_code": result.exit_code,
            "stdout": result.stdout[:64000], "stderr": result.stderr[:64000], "status": result.status.value,
            "stdout_truncated": result.stdout_truncated or len(result.stdout) > 64000,
            "stderr_truncated": result.stderr_truncated or len(result.stderr) > 64000}


@server.tool(annotations=ToolAnnotations(readOnlyHint=True))
def command_status(environment_id: str, command_id: str) -> dict:
    """Read the existing command ID and its observed ADX process state."""
    with sandbox(environment_id) as target:
        handle = target.commands.get(command_id)
        status = handle.poll().value
        if status in {"PENDING", "RUNNING"}:
            return {"environment_id": target.id, "command_id": handle.id, "status": status}
        return report(target.id, command_id, handle.wait(timeout=2))


@server.tool(annotations=ToolAnnotations(readOnlyHint=True))
def sandbox_info(environment_id: str) -> dict:
    """Read the assigned sandbox identity, state and resource limits."""
    with sandbox(environment_id) as target:
        info = target.get_info()
        return {"environment_id": info.id, "state": info.state, "cpu": info.cpu, "memory": info.memory}


@server.tool(annotations=ToolAnnotations(readOnlyHint=True))
def read_sandbox_text(environment_id: str, path: str) -> dict:
    """Read a text artifact through the ADX file API."""
    with sandbox(environment_id) as target:
        return {"environment_id": target.id, "text": target.files.read(path)}


if __name__ == "__main__":
    server.run(transport="stdio")
