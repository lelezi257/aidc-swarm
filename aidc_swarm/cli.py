"""AIDC site lifecycle commands."""
import argparse
import asyncio
import json
import os
from pathlib import Path
import secrets


def main() -> None:
    from aidc_swarm.config import SiteSettings

    parser = argparse.ArgumentParser(prog="aidc-swarm")
    commands = parser.add_subparsers(dest="command", required=True)
    init = commands.add_parser("init", help="create the site's initial identities")
    init.add_argument("--tenant", default="west")
    serve = commands.add_parser("serve", help="start the operator console")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8080)
    commands.add_parser("gateway", help="run a configured messaging adapter")
    args = parser.parse_args()
    site = SiteSettings.load()
    if args.command == "init":
        from aidc_swarm.host.models import require_identifier
        require_identifier("namespace_id", args.tenant)
        site.identities.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        people = [{"id": role, "role": role, "tenant": args.tenant,
                   "token": secrets.token_urlsafe(36), "grants": ["approve"] if role == "admin" else []}
                  for role in ("admin", "edit", "view", "alert")]
        with os.fdopen(os.open(site.identities, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "w") as stream:
            json.dump(people, stream)
        print(f"Created site identities at {site.identities}")
    elif args.command == "serve":
        import uvicorn
        browser_host = "127.0.0.1" if args.host == "0.0.0.0" else args.host
        print(f"工作台 http://{browser_host}:{args.port}/", flush=True)
        print(f"站点身份文件 {site.identities}，首次登录使用管理员条目的凭据。", flush=True)
        uvicorn.run("aidc_swarm.api.app:create_app", factory=True, host=args.host, port=args.port, access_log=False)
    else:
        from aidc_swarm.intake.gateway import main as run_gateway
        while asyncio.run(run_gateway()):
            pass


if __name__ == "__main__":
    main()
