"""ADX SDK adapter for a site-managed sandbox. The MCP process holds the tenant credential."""
import os
from contextlib import closing
from pathlib import Path

from adx_environment import ConnectionConfig, Environment
from mcp.server.fastmcp import FastMCP

server = FastMCP("ADX sandbox")
environment = os.environ["AIDC_ADX_ENVIRONMENT"]
connection = ConnectionConfig(server_address=os.environ["AIDC_ADX_ADDRESS"],
                              token=Path(os.environ["AIDC_ADX_TOKEN_FILE"]).read_text().strip(), verify_tls=True)


def sandbox(environment_id: str):
    if environment_id != environment:
        raise PermissionError("Sandbox is outside this connector's grant")
    return closing(Environment.from_id(environment_id, connection=connection))


@server.tool()
def command_run(environment_id: str, command: str, command_id: str) -> dict:
    """Run the approved site command in the assigned ADX environment."""
    with sandbox(environment_id) as target:
        handle = target.commands.run(command, background=True, command_id=command_id, timeout=30)
        result = handle.wait(timeout=35)
        return {"environment_id": target.id, "command_id": command_id, "exit_code": result.exit_code,
                "stdout": result.stdout, "stderr": result.stderr}


@server.tool()
def read_sandbox_text(environment_id: str, path: str) -> dict:
    """Read a text artifact through the ADX file API."""
    with sandbox(environment_id) as target:
        return {"environment_id": target.id, "text": target.files.read(path)}


if __name__ == "__main__":
    server.run(transport="stdio")
