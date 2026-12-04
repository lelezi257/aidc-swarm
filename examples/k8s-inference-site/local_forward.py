"""Keep a demo-owned SSH route to its Lima Kubernetes API available."""
from __future__ import annotations

import base64
import fcntl
import http.client
import json
import os
from pathlib import Path
import re
import signal
import ssl
import subprocess
import time


def tls_context(kubeconfig: Path, context: str | None) -> ssl.SSLContext:
    config = json.loads(kubeconfig.read_text())
    name = context or config["current-context"]
    cluster = next(row["context"]["cluster"] for row in config["contexts"] if row["name"] == name)
    ca = next(row["cluster"]["certificate-authority-data"] for row in config["clusters"] if row["name"] == cluster)
    return ssl.create_default_context(cadata=base64.b64decode(ca).decode("ascii"))


def reachable(port: int, tls: ssl.SSLContext) -> bool:
    connection = http.client.HTTPSConnection("127.0.0.1", port, timeout=1.25, context=tls)
    try:
        connection.request("GET", "/version")
        return connection.getresponse().status in {200, 401, 403}
    except (OSError, http.client.HTTPException):
        return False
    finally:
        connection.close()


def stop_owned(pidfile: Path, command: list[str]) -> None:
    if not pidfile.is_file():
        return
    try:
        pid = int(pidfile.read_text())
    except ValueError:
        return
    if pid <= 1:
        return
    def matches() -> bool:
        process = subprocess.run(["ps", "-p", str(pid), "-o", "command="],
                                 capture_output=True, text=True, check=False)
        return process.returncode == 0 and process.stdout.strip() == " ".join(command)

    if not matches():
        return
    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    deadline = time.monotonic() + 1
    while time.monotonic() < deadline:
        if not matches():
            return
        time.sleep(0.05)
    if matches():
        try:
            os.kill(pid, signal.SIGKILL)
        except ProcessLookupError:
            return
        deadline = time.monotonic() + 1
        while time.monotonic() < deadline:
            if not matches():
                return
            time.sleep(0.05)
        raise RuntimeError("无法关闭实验自己的失效转发进程")


def ensure_local_forward(data_dir: Path, state: dict, kubeconfig: Path, context: str | None = None) -> None:
    plan = state.get("local_forward")
    if not plan:
        return
    target = re.fullmatch(r"https://127\.0\.0\.1:([1-9][0-9]{0,4})", state.get("api_server") or "")
    instance = plan.get("instance", "")
    guest_port = plan.get("guest_port")
    if not target or not re.fullmatch(r"[a-z0-9][a-z0-9-]{0,50}", instance) or type(guest_port) is not int:
        raise RuntimeError("实验转发配置无效")
    port = int(target[1])
    if not 1 <= port <= 65535 or not 1 <= guest_port <= 65535:
        raise RuntimeError("实验转发端口无效")
    ssh_config = Path.home() / ".lima" / instance / "ssh.config"
    if not ssh_config.is_file():
        raise RuntimeError("找不到演练虚拟机的 SSH 配置")
    tls = tls_context(kubeconfig, context)
    if reachable(port, tls):
        return
    bind = f"127.0.0.1:{port}:127.0.0.1:{guest_port}"
    command = ["ssh", "-F", str(ssh_config), "-N", "-T", "-o", "ExitOnForwardFailure=yes",
               "-o", "ControlMaster=no", "-o", "ControlPath=none", "-o", "ControlPersist=no",
               "-o", "ServerAliveInterval=15", "-o", "ServerAliveCountMax=3", "-L", bind, "lima-" + instance]
    # The CLI and MCP can reach this path simultaneously.
    with (data_dir / "kube-forward.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if reachable(port, tls):
            return
        pidfile = data_dir / "kube-forward.pid"
        stop_owned(pidfile, command)
        with (data_dir / "kube-forward.log").open("ab") as log:
            transfer = subprocess.Popen(command, stdin=subprocess.DEVNULL, stdout=log, stderr=log,
                                        start_new_session=True)
        pidfile.write_text(str(transfer.pid))
        deadline = time.monotonic() + 7
        while time.monotonic() < deadline:
            if transfer.poll() is not None:
                break
            if reachable(port, tls):
                return
            time.sleep(0.15)
        if transfer.poll() is None:
            transfer.terminate()
        raise RuntimeError("无法重连演练 Kubernetes API，请检查演练虚拟机或本机转发端口")
