"""Run the AIDC Swarm product workflows from a clean checkout."""
import argparse
from concurrent.futures import ThreadPoolExecutor, as_completed
import json
import os
from pathlib import Path
import secrets
import shlex
import signal
import subprocess
import sys
import tempfile
import time

from check_pilot_resilience import SCENARIOS


ROOT = Path(__file__).resolve().parents[2]
HERE = Path(__file__).resolve().parent
FIELD = ("empty-station", "k8s-inference", "slurm-resume")
DEFAULT_CASES = (*SCENARIOS, *FIELD, "adx-only", "experience-impact")
CONTINUITY = ("gitea-continuity", "adx-live-followup", "slurm-takeover")
REAL_WORKLOADS = "real-workloads"
PILOT = ("approval-and-late-receipt", "manual-connection", "takeover-web", "investigation-web", "storage-pilot", "asset-market", "real-model-benchmark")
CASES = (*DEFAULT_CASES, *CONTINUITY, *PILOT, REAL_WORKLOADS)


class StepFailed(RuntimeError):
    pass


def save(path: Path, value) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n")


def run_step(directory: Path, name: str, command, *, environment=None, timeout=400, stdout_path=None):
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    log_path = directory / f"{name}.log"
    started = time.monotonic()
    with log_path.open("w") as log:
        log.write(f"$ {shlex.join(map(str, command))}\n")
        log.flush()
        with (stdout_path or log_path).open("a") as stream:
            child = subprocess.Popen(command, cwd=ROOT, env=environment, start_new_session=True,
                                     stdout=stream, stderr=stream if not stdout_path else log)
            try:
                status = child.wait(timeout=timeout)
            except (subprocess.TimeoutExpired, KeyboardInterrupt):
                if child.poll() is None:
                    try:
                        os.killpg(child.pid, signal.SIGINT)
                    except ProcessLookupError:
                        pass
                    try:
                        child.wait(timeout=12)
                    except subprocess.TimeoutExpired:
                        os.killpg(child.pid, signal.SIGKILL)
                        child.wait()
                log.seek(0, 2)
                log.write(f"\nInterrupted or timed out after {time.monotonic() - started:.1f}s\n")
                raise
    if status:
        raise StepFailed(f"{name} failed (exit {status}); {log_path}")


def python(script: str, *args):
    return [sys.executable, str(HERE / script), *map(str, args)]


def case_result(name, directory: Path, work):
    start = time.monotonic()
    try:
        work()
        status, detail = "passed", ""
    except subprocess.TimeoutExpired as exc:
        status, detail = "failed", f"Timed out after {exc.timeout}s; logs in {directory}"
    except (OSError, ValueError, StepFailed) as exc:
        status, detail = "failed", str(exc)
    return {"case": name, "status": status, "seconds": round(time.monotonic() - start, 2),
            "evidence": str(directory), "detail": detail}


def field_cases(output, selected, env, model_profile=None):
    real = selected == [REAL_WORKLOADS]
    field = output / ("field-real" if real else "field")
    field.mkdir(mode=0o700)
    suffix = secrets.token_hex(4)
    field_env = {**env, "AIDC_E2E_NAMESPACE": f"aidc-duty-e2e-{suffix}",
                 "AIDC_E2E_SLURM": f"aidc-duty-slurm-{suffix}", "AIDC_E2E_OWNER": f"e2e-{suffix}"}
    manifest = {key: field_env[key] for key in ("AIDC_E2E_NAMESPACE", "AIDC_E2E_SLURM", "AIDC_E2E_OWNER", "AIDC_E2E_KUBE_VM")}
    save(field / "resources.json", manifest)
    shell = ["sh", str(HERE / "prepare_duty_lab.sh")]
    job = field / "slurm-job"
    results = []
    try:
        prepared = case_result("field-prepare", field, lambda: run_step(
            field, "prepare", [*shell, "up"], environment=field_env, stdout_path=job, timeout=480))
        if prepared["status"] != "passed":
            return [{**prepared, "case": name} for name in selected]
        job_id = job.read_text().strip()
        if not job_id.isdecimal():
            return [{"case": name, "status": "failed", "evidence": str(field),
                     "detail": f"Unexpected Slurm job ID; {job}"} for name in selected]
        if real:
            target = output / REAL_WORKLOADS
            return [case_result(REAL_WORKLOADS, target, lambda: run_step(
                target, "scenario", python("check_real_workload_replay.py", "--job", job_id,
                                           "--artifacts", target, "--model-profile", model_profile),
                environment=field_env, timeout=1100))]
        if "empty-station" in selected:
            target = output / "empty-station"
            results.append(case_result("empty-station", target, lambda: run_step(
                target, "browser", python("check_regression_station.py", "empty", "--output", target), environment=field_env)))
        workloads = [name for name in ("k8s-inference", "slurm-resume") if name in selected]
        if "slurm-takeover" in selected:
            workloads.append("slurm-takeover")
        if workloads:
            target = output / "workloads"
            def run_workloads():
                command = python("check_duty_workbench.py", "--job", job_id, "--artifacts", target)
                if "slurm-takeover" in selected:
                    command.append("--takeover-drill")
                run_step(target, "browser", command, environment=field_env, timeout=720)
                report = json.loads((target / "receipts.json").read_text())
                if set(report["cases"]) != {"inference", "training"}:
                    raise StepFailed("The browser report is missing a workload case")
                if "slurm-takeover" in selected and not report["cases"]["training"].get("takeover"):
                    raise StepFailed("The browser report is missing the takeover and reconciliation evidence")
            result = case_result("workloads", target, run_workloads)
            results.extend({**result, "case": name} for name in workloads)
        return results
    finally:
        cleanup = case_result("field-real-cleanup" if real else "field-cleanup", field, lambda: run_step(
            field, "cleanup", [*shell, "down"], environment=field_env, timeout=220))
        save(field / "cleanup.json", cleanup)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    selection = parser.add_mutually_exclusive_group()
    selection.add_argument("--case", action="append", choices=CASES, help="Select a case; repeat to select more than one.")
    selection.add_argument("--faults-only", action="store_true", help="Run the eight loopback fault cases.")
    parser.add_argument("--list", action="store_true", help="List available cases and exit.")
    parser.add_argument("--output", type=Path, help="New evidence directory; otherwise create one under the system temporary directory.")
    parser.add_argument("--model-profile", type=Path, help="Private JSON path for real-model checks.")
    parser.add_argument("--with-real-workloads", action="store_true",
                        help="Add a separate K8s and Slurm workload replay using the real model.")
    parser.add_argument("--with-pilot-readiness", action="store_true", help="Add the pilot safety, Web and real-model cases.")
    parser.add_argument("--reviewer-profile", type=Path, help="Private JSON for the independent benchmark model.")
    parser.add_argument("--with-continuity", action="store_true", help="Add the three cross-channel and live-action drills.")
    parser.add_argument("--adx-profile", type=Path, help="Private JSON path for the ADX lab case.")
    parser.add_argument("--kube-vm", default="aidc-customer-k8s", help="Existing Lima VM for the disposable Kubernetes fixtures.")
    parser.add_argument("--chromium", type=Path, help="Existing Chromium binary; otherwise use the Playwright-managed Chromium.")
    args = parser.parse_args()
    if args.list:
        print("\n".join(CASES))
        return 0
    requested = set(SCENARIOS if args.faults_only else args.case or DEFAULT_CASES)
    if args.with_real_workloads:
        requested.add(REAL_WORKLOADS)
    if args.with_continuity:
        requested.update(CONTINUITY)
    if args.with_pilot_readiness:
        requested.update(PILOT)
    if "real-model-benchmark" in requested and not (args.model_profile and args.reviewer_profile):
        parser.error("--model-profile and --reviewer-profile are required for the real-model benchmark")
    if requested & {"experience-impact", "asset-market", REAL_WORKLOADS} and not args.model_profile:
        parser.error("--model-profile is required for the experience, asset market and real workload cases")
    if requested & {"adx-only", "adx-live-followup"} and not args.adx_profile:
        parser.error("--adx-profile is required for the ADX cases")
    # The two live drills share one browser session and shift calendar.
    selected = requested | ({"k8s-inference", "slurm-resume"} if requested & {"k8s-inference", "slurm-resume", "slurm-takeover"} else set())
    os.umask(0o077)
    if args.output:
        output = args.output.resolve()
        output.mkdir(mode=0o700, parents=True)
    else:
        output = Path(tempfile.mkdtemp(prefix="aidc-e2e-"))
    print(f"Evidence: {output}", flush=True)
    env = {**os.environ, "AIDC_E2E_KUBE_VM": args.kube_vm, "NODE_PATH": str(ROOT / "web/node_modules")}
    if args.chromium:
        env["CHROMIUM_EXECUTABLE"] = str(args.chromium.resolve(strict=True))
    started = time.monotonic()
    version = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
    rows = []

    def summary(*, finished=False):
        save(output / "summary.json", {"commit": version, "requested": [name for name in CASES if name in requested],
                                     "selected": [name for name in CASES if name in selected], "results": rows,
                                     "finished": finished,
                                     "seconds": round(time.monotonic() - started, 2)})

    browser_cases = {"lost_receipt", "empty-station", "k8s-inference", "slurm-resume", "adx-only", *CONTINUITY, "manual-connection", "takeover-web", "investigation-web", "storage-pilot", "asset-market"}
    needs_browser = bool(selected & browser_cases)
    if needs_browser or not (ROOT / "aidc_swarm/api/assets/console.js").is_file():
        def prepare():
            if not (ROOT / "web/node_modules/playwright/package.json").is_file():
                run_step(output, "npm-ci", ["npm", "--prefix", "web", "ci"], environment=env, timeout=300)
            run_step(output, "web-build", ["npm", "--prefix", "web", "run", "build"], environment=env)
            if needs_browser and "CHROMIUM_EXECUTABLE" not in env:
                run_step(output, "browser-install", ["node", "web/node_modules/playwright/cli.js", "install", "chromium"],
                         environment=env, timeout=350)
        prepared = case_result("web-prepare", output, prepare)
        if prepared["status"] != "passed":
            rows.append(prepared)
            summary(finished=True)
            print(prepared["detail"], file=sys.stderr)
            return 1
    with ThreadPoolExecutor(max_workers=4) as pool, ThreadPoolExecutor(max_workers=1) as model_pool:
        futures = []
        for name in SCENARIOS:
            if name not in selected:
                continue
            def pilot(case=name):
                target = output / case
                command = python("check_pilot_resilience.py", case, "--output", target)
                if case == "lost_receipt":
                    command.append("--browser")
                return [case_result(case, target, lambda: run_step(target, "scenario", command, environment=env))]
            futures.append(pool.submit(pilot))
        field_selected = [name for name in (*FIELD, "slurm-takeover") if name in selected]
        if field_selected:
            futures.append(pool.submit(field_cases, output, field_selected, env))
        for name, profile, script in (
            ("adx-only", args.adx_profile, "check_regression_station.py"),
            ("experience-impact", args.model_profile, "check_experience_impact.py"),
        ):
            if name not in selected:
                continue
            def extra(case=name, target_script=script, settings=profile):
                target = output / case
                extra_args = ("adx-only", "--adx-profile") if case == "adx-only" else ("--model-profile",)
                command = python(target_script, *extra_args, settings.resolve(strict=True), "--output", target)
                return [case_result(case, target, lambda: run_step(target, "scenario", command, environment=env, timeout=900))]
            executor = model_pool if name == "experience-impact" else pool
            futures.append(executor.submit(extra))
        for name in ("gitea-continuity", "adx-live-followup"):
            if name not in selected:
                continue
            def continuation(case=name):
                target = output / case
                command = python("check_task_continuity.py", case, "--output", target)
                if case == "adx-live-followup":
                    command += ["--adx-profile", str(args.adx_profile.resolve(strict=True))]
                return [case_result(case, target, lambda: run_step(target, "scenario", command,
                                                                   environment=env, timeout=480))]
            futures.append(pool.submit(continuation))
        for name in PILOT:
            if name not in selected:
                continue
            def pilot_readiness(case=name):
                target = output / case
                if case == "approval-and-late-receipt":
                    command = python("check_pilot_safety.py", "--output", target)
                elif case == "asset-market":
                    command = python("check_asset_market.py", "--profile-json", args.model_profile.resolve(strict=True),
                                     "--receipt", target / "evidence.json", "--browser-trace", target / "trace.png")
                elif case == "real-model-benchmark":
                    command = python("check_pilot_benchmark.py", "--output", target, "--model-profile",
                                     args.model_profile.resolve(strict=True), "--reviewer-profile",
                                     args.reviewer_profile.resolve(strict=True))
                else:
                    command = python("check_pilot_web.py", case, "--output", target)
                return [case_result(case, target, lambda: run_step(target, "scenario", command,
                                                                   environment=env, timeout=850))]
            executor = model_pool if name in {"asset-market", "real-model-benchmark"} else pool
            futures.append(executor.submit(pilot_readiness))
        if REAL_WORKLOADS in selected:
            futures.append(model_pool.submit(field_cases, output, [REAL_WORKLOADS], env, args.model_profile.resolve(strict=True)))
        for future in as_completed(futures):
            try:
                completed = future.result()
            except (OSError, ValueError, StepFailed, subprocess.TimeoutExpired) as exc:
                completed = [{"case": "setup", "status": "failed", "evidence": str(output), "detail": str(exc)}]
            for row in completed:
                print(f"{row['status'].upper():6s} {row['case']}  {row['evidence']}", flush=True)
                if row["detail"]:
                    print(f"       {row['detail']}", flush=True)
            rows.extend(completed)
            summary()
    for field, required in (("field", bool(selected & set(FIELD))), ("field-real", REAL_WORKLOADS in selected)):
        cleanup = output / field / "cleanup.json"
        if cleanup.is_file():
            result = json.loads(cleanup.read_text())
            rows.append(result)
            print(f"{result['status'].upper():6s} {result['case']}  {result['evidence']}", flush=True)
            if result["detail"]:
                print(f"       {result['detail']}", flush=True)
        elif required:
            rows.append({"case": field + "-cleanup", "status": "failed", "evidence": str(output / field),
                         "detail": "No cleanup result found"})
    summary(finished=True)
    passed = {row["case"] for row in rows if row["status"] == "passed"}
    return int(not selected <= passed or any(row["status"] == "failed" for row in rows))


if __name__ == "__main__":
    raise SystemExit(main())
