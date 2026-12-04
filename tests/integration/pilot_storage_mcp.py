"""An external storage monitor. Every observation reads a real isolated directory."""
import argparse
import json
import time
import shutil
from pathlib import Path

from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations
from starlette.responses import PlainTextResponse
from uvicorn import run


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("root", type=Path)
    parser.add_argument("port", type=int)
    options = parser.parse_args()
    mcp = FastMCP("storage monitor", host="127.0.0.1", port=options.port)

    volume = options.root / "volume"
    sample = volume / "sample"
    delay = volume / "slow-read"
    journal = volume / "action-receipt.json"
    readonly = ToolAnnotations(readOnlyHint=True, destructiveHint=False)

    @mcp.tool(annotations=readonly)
    def inspect_volume() -> dict:
        started = time.monotonic()
        if delay.exists():
            time.sleep(0.22)
        contents = sample.read_bytes()
        elapsed = int((time.monotonic()-started)*1000)
        return {"volume": "edge-volume", "sample_bytes": len(contents), "elapsed_ms": elapsed,
                "healthy": elapsed < 150, "checked_at": time.time(),
                "available_bytes": shutil.disk_usage(sample).free}

    @mcp.tool(annotations=readonly)
    def verify_volume() -> dict:
        return inspect_volume()

    @mcp.tool(annotations=readonly)
    def action_status(operation: str) -> dict:
        if journal.exists():
            result = json.loads(journal.read_text())
            if result["operation"] == operation:
                return result
        return {"state": "missing"}

    @mcp.tool()
    def restore_volume(operation: str) -> dict:
        if journal.exists():
            earlier = action_status(operation)
            if earlier["state"] == "executed":
                return earlier
            return {"state": "already_restored"}
        delay.unlink()
        result = {"operation": operation, "volume": "edge-volume", "state": "executed"}
        with journal.open("x") as stream:
            json.dump(result, stream)
        return result

    server = mcp.streamable_http_app()

    @server.middleware("http")
    async def check_access(request, call_next):
        if request.url.path == "/mcp" and request.headers.get("Authorization") != "Bearer loopback-demo":
            return PlainTextResponse("Access required", status_code=401)
        return await call_next(request)

    run(server, host="127.0.0.1", port=options.port, access_log=False)


if __name__ == "__main__":
    main()
