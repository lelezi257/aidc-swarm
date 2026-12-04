"""Small CPU training loop with a durable checkpoint and an injectable progress stall."""
import json
import os
from pathlib import Path
from random import Random
from time import sleep

lab = Path("/lab")
checkpoint = lab / "checkpoint.json"
previous = json.loads(checkpoint.read_text()) if checkpoint.exists() else {"step": 0, "weight": 0.0}
step, weight = previous["step"], previous["weight"]
restart = int(os.environ.get("SLURM_RESTART_COUNT", "0"))
(lab / "resumed.json").write_text(json.dumps({"resumed_from": step, "restart": restart}))

while True:
    if restart or not (lab / "stall").exists():
        x = Random(step).random()
        weight -= 0.1 * (weight * x - 3 * x) * x
        step += 1
        temp = checkpoint.with_suffix(".tmp")
        temp.write_text(json.dumps({"step": step, "weight": weight, "restart": restart}))
        temp.replace(checkpoint)
    sleep(0.4)
