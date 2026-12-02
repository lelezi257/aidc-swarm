"""Copy a stopped, dedicated AIDC data volume to a new protected directory, or restore it."""

import argparse
import fcntl
import hashlib
import json
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile


def inventory(root):
    records = {}
    for p in sorted(root.rglob("*")):
        rel = p.relative_to(root).as_posix()
        if p.is_symlink():
            target = os.readlink(p)
            if os.path.isabs(target) or not (
                p.parent / target
            ).resolve().is_relative_to(root):
                raise ValueError(f"Unsafe link in snapshot: {rel}")
            records[rel] = {"link": target}
        elif p.is_file():
            with p.open("rb") as f:
                records[rel] = {
                    "sha256": hashlib.file_digest(f, "sha256").hexdigest(),
                    "size": p.stat().st_size,
                }
        elif not p.is_dir():
            raise ValueError(f"Unsupported filesystem entry: {rel}")
    return records


def copy_verified(source, target, restore):
    source = source.resolve(strict=True)
    target = target.resolve()
    if target.exists() or target.is_relative_to(source):
        raise ValueError("Select a new destination outside the source")
    content = source / "data" if restore else source
    if restore:
        expected = json.loads((source / "manifest.json").read_text())
        if inventory(content) != expected:
            raise ValueError("Snapshot manifest verification failed")
    lock_path = content / "aidc" / "dispatcher.lock"
    with lock_path.open("rb" if restore else "ab") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        for db in (content / "aidc").glob("*.sqlite3"):
            with sqlite3.connect(f"file:{db}?mode=ro", uri=True) as conn:
                if conn.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                    raise ValueError(f"SQLite check failed for {db.name}")
        with tempfile.TemporaryDirectory(dir=target.parent) as folder:
            tmp = Path(folder) / "result"
            dest = tmp if restore else tmp / "data"
            dest.parent.mkdir(exist_ok=True)
            shutil.copytree(content, dest, symlinks=True)
            os.chmod(tmp, 0o700)
            observed = inventory(dest)
            if observed != inventory(content):
                raise ValueError("Copied data differs from the source")
            if not restore:
                (tmp / "manifest.json").write_text(json.dumps(observed, sort_keys=True))
            if target.exists():
                raise FileExistsError(target)
            tmp.rename(target)
    return len(observed)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=("backup", "restore"))
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    print(
        "Verified files:",
        copy_verified(args.source, args.destination, args.operation == "restore"),
    )
