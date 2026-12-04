"""Save two local-demo model profiles and restore them into an empty tenant."""
import argparse
import json
import os
from pathlib import Path
import sqlite3
import tempfile
from urllib.parse import urlsplit

from cryptography.fernet import Fernet

from aidc_swarm.agents.models import ModelProfiles
from aidc_swarm.config import SiteSettings


def write_private(path, data):
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
        stream.write(data)
        filename = stream.name
    os.replace(filename, path)


def save(args, cipher):
    database = args.data / "aidc" / "models.sqlite3"
    native_key = args.data / "aidc" / "model.key"
    native_cipher = Fernet(native_key.read_bytes())
    with sqlite3.connect(database.as_uri() + "?mode=ro", uri=True) as db:
        db.row_factory = sqlite3.Row
        models = [dict(row) for row in db.execute("""
            SELECT p.label,p.model,p.endpoint,p.credential,p.status,p.probe,
                   COALESCE(d.profile=p.id,0) AS is_default
            FROM profiles p LEFT JOIN defaults d ON d.tenant=p.tenant
            WHERE p.tenant=? ORDER BY p.id
        """, (args.tenant,))]
    if len(models) != 2 or sum(p["is_default"] for p in models) != 1:
        raise SystemExit("源站点必须有两条模型配置和一个默认模型")
    for model in models:
        model["key"] = native_cipher.decrypt(model.pop("credential")).decode()
    write_private(args.bundle, cipher.encrypt(json.dumps(models, ensure_ascii=False).encode()))
    print("已保存两条模型配置及默认模型")


def restore(models, tenant):
    area = SiteSettings.load().data / "aidc"
    area.mkdir(mode=0o700, parents=True, exist_ok=True)
    profiles = ModelProfiles(area)
    with profiles.connect() as db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute("SELECT 1 FROM profiles WHERE tenant=?", (tenant,)).fetchone():
            print("站点已有模型，继续使用当前配置")
            return
        for model in models:
            profiles.validate_endpoint(model["endpoint"])
            ident = db.execute(
                "INSERT INTO profiles(tenant,label,model,endpoint,credential,status,probe) VALUES(?,?,?,?,?,?,?)",
                (tenant, model["label"], model["model"], model["endpoint"],
                 profiles.cipher.encrypt(model["key"].encode()), model["status"], model["probe"]),
            ).lastrowid
            if model["is_default"]:
                db.execute("INSERT INTO defaults VALUES(?,?)", (tenant, ident))
    print("已恢复两条模型配置及默认模型")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--bundle", type=Path, required=True)
    parser.add_argument("--key", type=Path, required=True)
    command = parser.add_subparsers(dest="command", required=True)
    export = command.add_parser("save")
    export.add_argument("--data", type=lambda p: Path(p).resolve(), required=True)
    export.add_argument("--tenant", required=True)
    load = command.add_parser("restore")
    load.add_argument("--tenant", required=True)
    command.add_parser("hosts")
    command.add_parser("http-origins")
    args = parser.parse_args()
    if args.command == "save" and not args.key.exists():
        if args.bundle.exists():
            raise SystemExit("现有备份缺少加密钥匙")
        write_private(args.key, Fernet.generate_key())
    cipher = Fernet(args.key.read_bytes())
    if args.command == "save":
        save(args, cipher)
    else:
        models = json.loads(cipher.decrypt(args.bundle.read_bytes()))
        if args.command == "restore":
            restore(models, args.tenant)
        elif args.command == "hosts":
            print(",".join(sorted({urlsplit(row["endpoint"]).hostname for row in models})))
        else:
            urls = [urlsplit(row["endpoint"]) for row in models]
            print(",".join(sorted({f"http://{url.netloc}" for url in urls if url.scheme == "http"})))


if __name__ == "__main__":
    main()
