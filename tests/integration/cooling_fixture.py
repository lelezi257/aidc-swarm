"""Test-only closed-loop CDU simulator. State changes in a private JSON file."""
import json
from datetime import datetime, timezone
from pathlib import Path
import sys
from mcp.server.fastmcp import FastMCP

state=Path(sys.argv[1])
app=FastMCP("Loopback cooling station")


@app.tool()
def flow_sample() -> dict:
    """Measure the current simulated flow on the loop."""
    return {**json.loads(state.read_text()),"sampled_at":datetime.now(timezone.utc).isoformat(),"site":"验收冷却站","signal":"流量","unit":"L/min"}


@app.tool()
def enable_spare(operation:str) -> dict:
    """Switch the simulator to the available pump and return its command receipt."""
    data=json.loads(state.read_text())
    data.update(flow_lpm=42,pump="spare",operation=operation)
    state.write_text(json.dumps(data))
    return {"operation":operation,"target":data["resource"],"state":"applied"}


if __name__=="__main__":
    app.run(transport="stdio")
