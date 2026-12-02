"""Fixed model decisions for measuring queue recovery independently of an LLM provider."""
import time
from http.server import ThreadingHTTPServer
from pathlib import Path

from observability_model_fixture import Handler


class RecoveryHandler(Handler):
    def choose(self, body):
        messages = body["messages"]
        if messages[-1]["role"] != "user":
            return None
        tools = [t["function"]["name"] for t in body.get("tools", [])]
        text = str(messages[-1]["content"])
        if "g5-burst-" in text and '"workers"' in text:
            delegate = next((name for name in tools if name.endswith("delegate_task")), None)
            if delegate:
                return delegate, {"worker": Path("/tmp/worker").read_text().strip(),
                                  "question": "Read this case's original intake evidence."}
        read = next((name for name in tools if name.endswith("read_case_input")), None)
        if read:
            # Let the controller hold dispatch after a real worker is running but before its return.
            gate = Path("/gate")
            (gate / "worker-started").touch()
            deadline = time.monotonic() + 90
            while not (gate / "release").exists():
                if time.monotonic() > deadline:
                    raise RuntimeError("Timed out waiting for admission hold")
                time.sleep(0.1)
            return read, {}
        return None


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8081), RecoveryHandler).serve_forever()
