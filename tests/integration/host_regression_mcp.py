"""A loopback-only MCP fixture for replaying the host upgrade without ADX infrastructure."""
import argparse
import re
from pathlib import Path

from mcp.server.fastmcp import FastMCP

mcp = FastMCP("Isolated upgrade test marker")
ENVIRONMENT = "host-regression"
root: Path


@mcp.tool()
def command_run(environment_id: str, command_id: str, command: str) -> dict:
    match = re.fullmatch(r"printf %s (ADX-[0-9a-f]{16}) > /tmp/(aidc-case-proof-[0-9a-f]{16})", command)
    if environment_id != ENVIRONMENT or not match:
        raise ValueError("Unsupported test input")
    (root / match[2]).write_text(match[1])
    return {"exit_code": 0, "command_id": command_id, "environment_id": environment_id}


@mcp.tool()
def read_sandbox_text(environment_id: str, path: str) -> dict:
    match = re.fullmatch(r"/tmp/(aidc-case-proof-[0-9a-f]{16})", path)
    if environment_id != ENVIRONMENT or not match:
        raise ValueError("Unsupported test input")
    return {"text": (root / match[1]).read_text()}


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("data_dir", type=Path, help="Existing private directory for test markers")
    root = parser.parse_args().data_dir
    mcp.run(transport="stdio")
