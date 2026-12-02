"""Create local operator identities without printing tokens or replacing existing accounts."""
import argparse
import json
import os
import secrets
from pathlib import Path

parser = argparse.ArgumentParser()
parser.add_argument("directory", type=Path)
parser.add_argument("--tenant", default="west")
args = parser.parse_args()
os.umask(0o077)
args.directory.mkdir(parents=True,exist_ok=True)
path = args.directory / "identities.json"
rows = [{"id": role,"tenant":args.tenant,"role":role,"grants":["approve"] if role=="admin" else [],"token":secrets.token_urlsafe(36)}
        for role in ("admin","edit","view","alert")]
with path.open("x") as stream:
    json.dump(rows, stream, indent=2)
print(f"Created site identities at {path}.")
