"""Scripted OpenAI-compatible provider for the observability wire acceptance only."""
import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Lock
import time
from uuid import uuid4


class Handler(BaseHTTPRequestHandler):
    lock = Lock()
    steps = {"chief": 0, "worker": 0}

    def log_message(self, *args):
        pass

    def choose(self, body):
        tools = {t.get("function", {}).get("name", "") for t in body.get("tools", [])}
        delegate = next((name for name in tools if name.endswith("delegate_task")), None)
        read = next((name for name in tools if name.endswith("read_site_evidence")), None)
        call = None
        with self.lock:
            if delegate and self.steps["chief"] == 0:
                worker = Path("/tmp/worker").read_text().strip()
                call = (delegate, {"worker": worker, "question":"读取此告警对象的实际指标和日志"})
                self.steps["chief"] += 1
            elif read and self.steps["worker"] < 2:
                binding = ("metric", "log")[self.steps["worker"]]
                call = (read, {"server":"grafana", "binding":binding})
                self.steps["worker"] += 1
        print(json.dumps({"provided_tools":len(tools),"delegate_available":bool(delegate),"site_read_available":bool(read),
                          "selected":call[0] if call else None}), flush=True)
        return call

    def answer(self, body):
        return "现场结果已提交。"

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        call = self.choose(body)
        content = {"role":"assistant","content":self.answer(body) if call is None else ""}
        reason = "stop"
        if call:
            reason = "tool_calls"
            content = {"role":"assistant","tool_calls":[{"type":"function","id":"call_"+uuid4().hex,
                       "function":{"name":call[0],"arguments":json.dumps(call[1],ensure_ascii=False)}}]}
        base = {"id":"fixture-"+uuid4().hex,"model":"wiretest","created":int(time.time())}
        self.send_response(200)
        stream = body.get("stream")
        self.send_header("Content-Type","text/event-stream" if stream else "application/json")
        self.end_headers()
        if stream:
            if call:
                content["tool_calls"][0]["index"]=0
            for delta, finish in [(content,None),({},reason)]:
                chunk={**base,"object":"chat.completion.chunk","choices":[{"index":0,"delta":delta,"finish_reason":finish}]}
                self.wfile.write(b"data: "+json.dumps(chunk).encode()+b"\n\n")
            self.wfile.write(b"data: [DONE]\n\n")
        else:
            self.wfile.write(json.dumps({**base,"object":"chat.completion","choices":[{"index":0,"message":content,
                             "finish_reason":reason}],"usage":{"prompt_tokens":1,"completion_tokens":1,"total_tokens":2}}).encode())


if __name__ == "__main__":
    ThreadingHTTPServer(("0.0.0.0", 8081), Handler).serve_forever()
