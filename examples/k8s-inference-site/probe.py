"""Generate traffic against the actual model endpoint and publish observed availability."""
import json
import os
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

healthy = 0


def completion():
    route = os.environ["INFERENCE_URL"]
    try:
        request = Request(route, headers={"Content-Type": "application/json"},
                          data=b'{"model":"smollm2","prompt":"The sky is","max_tokens":5,"temperature":0}')
        with urlopen(request, timeout=4) as response:
            body = json.load(response)
            text = body["choices"][0]["text"]
            return {"status": response.status, "completion_id": body.get("id"), "success": bool(text.strip()),
                    "text": text, "sampled_at": time.time(), "target": route}
    except (OSError, ValueError, KeyError, IndexError) as exc:
        return {"success": False, "detail": str(exc), "sampled_at": time.time(), "target": route}


def sample():
    global healthy
    while True:
        result = completion()
        healthy = int(result["success"])
        print(json.dumps(result), flush=True)
        time.sleep(5)


class Metrics(BaseHTTPRequestHandler):
    def do_GET(self):
        path = urlsplit(self.path).path
        if path == "/metrics":
            content_type = "text/plain; version=0.0.4"
            body = f"# TYPE inference_request_success gauge\ninference_request_success {healthy}\n"
        elif path == "/verify":
            content_type = "application/json"
            body = json.dumps(completion())
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", content_type)
        self.end_headers()
        self.wfile.write(body.encode())

    def log_message(self, *args):
        pass


threading.Thread(target=sample, daemon=True).start()
ThreadingHTTPServer(("", 8080), Metrics).serve_forever()
