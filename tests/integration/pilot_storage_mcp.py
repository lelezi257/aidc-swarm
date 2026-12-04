"""An external storage monitor. Every observation reads a real isolated directory."""
import argparse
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

    @mcp.tool(annotations=ToolAnnotations(readOnlyHint=True, destructiveHint=False))
    def inspect_volume() -> dict:
        sample = options.root / "volume/sample"
        return {"volume": "edge-volume", "sample_bytes": sample.stat().st_size,
                "available_bytes": shutil.disk_usage(sample).free}

    server = mcp.streamable_http_app()

    @server.middleware("http")
    async def check_access(request, call_next):
        if request.url.path == "/mcp" and request.headers.get("Authorization") != "Bearer loopback-demo":
            return PlainTextResponse("Access required", status_code=401)
        return await call_next(request)

    run(server, host="127.0.0.1", port=options.port, access_log=False)


if __name__ == "__main__":
    main()
