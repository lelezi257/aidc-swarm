"""Local, read-only site probes for the published-experience acceptance."""
from datetime import datetime, timezone
from pathlib import Path
import shutil
from uuid import uuid4

from mcp.server.fastmcp import FastMCP

mcp = FastMCP("experience-test-site")


@mcp.tool()
def process_probe() -> dict:
    """Return a readiness marker for the test worker."""
    return {"kind": "process", "worker_ready": True, "at": datetime.now(timezone.utc).isoformat()}


@mcp.tool()
def business_probe() -> dict:
    """Return a unique synthetic transaction receipt for this test invocation."""
    return {"kind": "synthetic_completion", "http_status": 200, "id": "sim-" + uuid4().hex,
            "at": datetime.now(timezone.utc).isoformat()}


@mcp.tool()
def storage_probe() -> dict:
    """Read current filesystem usage of the lab's temporary data volume."""
    usage = shutil.disk_usage(Path.cwd())
    return {"kind": "disk_usage", "free_bytes": usage.free, "total_bytes": usage.total,
            "at": datetime.now(timezone.utc).isoformat()}


if __name__ == "__main__":
    mcp.run(transport="stdio")
