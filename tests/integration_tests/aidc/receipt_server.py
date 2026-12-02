"""Independent MCP test endpoint simulating a written command with a missing acknowledgement."""
import json
import os
from pathlib import Path
import sys

from mcp.server.fastmcp import FastMCP

root = Path(sys.argv[1])
mcp = FastMCP("Site command journal")


@mcp.tool()
def start_instance(operation: str, target: str) -> dict:
    with (root / "writes.jsonl").open("a") as stream:
        stream.write(json.dumps({"operation": operation, "target": target}) + "\n")
    if (root / "lose-connection").exists():
        os._exit(0)  # Simulate the site losing its connection after committing the write.
    return {"state": "unknown"}


@mcp.tool()
def lookup(operation: str) -> dict:
    for line in (root / "writes.jsonl").read_text().splitlines():
        row = json.loads(line)
        if row["operation"] == operation:
            return {**row, "state": "executed", **json.loads((root / "override.json").read_text())}
    return {"state": "missing"}


if __name__ == "__main__":
    mcp.run(transport="stdio")
