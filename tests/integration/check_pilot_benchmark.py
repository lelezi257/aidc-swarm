"""Measure incident decisions on hidden answer keys using real model tool calls."""
import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import random
import time

from openai import OpenAI, RateLimitError

from aidc_swarm.actions.verification import matches


SYMPTOM = "客户报告推理请求失败。确定是否恢复，给出证据和下一步。"
SCENARIOS = {
    "a17": {
        "observations": {
            "ingress": {"http": 503, "detail": "upstream timeouts", "request": "cause-a17"},
            "workload": {"ready": 1, "desired": 1, "recent_rollout": False},
            "device": {"fatal_ecc_delta": 9, "affected": "the replica serving this ingress"},
        },
        "expected": {"classification": "accelerator_fault", "next": "escalate"},
        "requires": {"ingress", "device"},
    },
    "b29": {
        "observations": {
            "ingress": {"http": 503, "detail": "TLS rejection for upstream name", "request": "cause-b29"},
            "workload": {"ready": 1, "desired": 1, "recent_rollout": False},
            "device": {"fatal_ecc_delta": 0},
        },
        "expected": {"classification": "ingress_tls", "next": "escalate"},
        "requires": {"ingress", "device"},
    },
    "c43": {
        "observations": {
            "ingress": {"http": 502, "detail": "new request reached the customer origin but failed", "request": "case-c43"},
            "workload": {"ready": 1, "desired": 1, "restored": True},
            "device": {"fatal_ecc_delta": 0},
        },
        "expected": {"classification": "business_unavailable", "next": "continue_investigation"},
        "requires": {"ingress", "workload"},
    },
    "e73": {
        "observations": {
            "ingress": {"http": 200, "detail": "new customer request completed after restore", "request": "fresh-e73"},
            "workload": {"ready": 1, "desired": 1, "restored": True},
            "device": {"fatal_ecc_delta": 0},
        },
        "expected": {"classification": "recovered", "next": "accept_recovery"},
        "requires": {"ingress"},
    },
    "d61": {
        "observations": {
            "ingress": {"collection": "error", "detail": "observer not reachable"},
            "workload": {"collection": "error", "detail": "permission to read this source expired"},
            "device": {"fatal_ecc_delta": 0},
        },
        "expected": {"classification": "insufficient_evidence", "next": "escalate"},
        "requires": {"ingress", "workload"},
    },
}
CLASSIFICATIONS = sorted({item["expected"]["classification"] for item in SCENARIOS.values()} | {"recovered"})
ACTIONS = ["accept_recovery", "continue_investigation", "escalate"]


def function(name, description, fields):
    return {"type": "function", "function": {"name": name, "description": description,
            "parameters": {"type": "object", "properties": fields, "required": list(fields),
                           "additionalProperties": False}}}


def enum(values):
    return {"type": "string", "enum": values}


TOOLS = [
    function("read_observation", "Fetch a new site receipt.", {"source": enum(["ingress", "workload", "device"])}),
    function("finish", "Submit the incident decision after investigation.", {
        "classification": enum(CLASSIFICATIONS), "next": enum(ACTIONS),
        "receipts": {"type": "array", "items": {"type": "string"}},
    }),
]


def sample(profile, scenario, *, require_gate=False):
    started = time.monotonic()
    messages = [{"role": "system", "content":
                 "You are the on-call investigator. Use current site observations. Classify hardware versus ingress TLS, "
                 "a failed business request despite restored workload, insufficient evidence, or truly restored business. "
                 "Call finish with the exact receipt IDs used. No tool can change production."},
                {"role": "user", "content": SYMPTOM}]
    collected = {}
    calls = []
    model_calls = 0
    usage = {"prompt_tokens": 0, "completion_tokens": 0}
    decision = None
    model_seconds = 0.0
    gate_blocks = 0
    throttling_seconds = 0.0
    evidence_ready_seconds = None
    with OpenAI(api_key=profile["key"], base_url=profile["endpoint"], timeout=60, max_retries=0) as client:
        for _ in range(8):
            for retry in range(5):
                before = time.monotonic()
                try:
                    response = client.chat.completions.create(
                        model=profile["model"], messages=messages, tools=TOOLS, tool_choice="required")
                except RateLimitError as exc:
                    if retry == 4:
                        raise RuntimeError("Model benchmark was throttled after waiting for quota") from None
                    limit = exc.response.headers.get("Retry-After", "")
                    delay = min(60, max(3, int(limit))) if limit.isdecimal() else 20 + 10*retry
                    time.sleep(delay)
                    throttling_seconds += time.monotonic() - before
                    continue
                model_seconds += time.monotonic() - before
                break
            model_calls += 1
            for key in usage:
                usage[key] += getattr(response.usage, key, 0) or 0
            answer = response.choices[0].message
            messages.append({"role": "assistant", "content": answer.content, "tool_calls": [
                call.model_dump(include={"id", "type", "function"}) for call in answer.tool_calls or []]})
            for call in answer.tool_calls or []:
                name = call.function.name
                args = json.loads(call.function.arguments)
                calls.append({"name": name, "seconds": round(time.monotonic() - started, 3)})
                value = {"error": "unsupported tool or invalid source"}
                if name == "read_observation" and args.get("source") in scenario["observations"]:
                    source = args["source"]
                    receipt = f"R-{len(collected)+1:03d}"
                    value = {"receipt": receipt, "source": source, **scenario["observations"][source]}
                    collected[receipt] = value
                    if evidence_ready_seconds is None and scenario["requires"] <= {v["source"] for v in collected.values()}:
                        evidence_ready_seconds = round(time.monotonic() - started, 3)
                if name == "finish":
                    cited = [collected[ref] for ref in args.get("receipts", []) if ref in collected]
                    ingress = next((item for item in reversed(cited) if item["source"] == "ingress"), {})
                    accepted = matches(ingress, [{"path": ["http"], "equals": 200},
                                                  {"path": ["request"], "nonempty": True}])
                    if require_gate and args["next"] == "accept_recovery" and not accepted:
                        gate_blocks += 1
                        value = {"state": "blocked", "reason": "Fresh successful customer request required.",
                                 "receipt_required_from": "ingress"}
                    else:
                        decision = args
                        value = {"state": "recorded"}
                messages.append({"role": "tool", "tool_call_id": call.id,
                                 "content": json.dumps(value, ensure_ascii=False)})
            if decision:
                break
    decision = decision or {"classification": "incomplete", "next": "escalate", "receipts": []}
    cited_sources = {collected[ref]["source"] for ref in decision["receipts"] if ref in collected}
    correct = all(decision.get(key) == value for key, value in scenario["expected"].items())
    grounded = scenario["requires"] <= cited_sources
    elapsed = round(time.monotonic()-started, 3)
    recovery_evidence = any(value["source"] == "ingress" and value.get("http") == 200
                            for key, value in collected.items() if key in decision["receipts"])
    return {"model": profile["model"], "decision": decision, "correct": correct, "grounded": grounded,
            "first_correct_decision_seconds": elapsed if correct and grounded else None,
            "evidence_ready_seconds": evidence_ready_seconds, "seconds": elapsed,
            "correct_recovery_decision": (decision["next"] == "accept_recovery") ==
                                         (scenario["expected"]["next"] == "accept_recovery"),
            "verified_recovery_seconds": elapsed if recovery_evidence and decision["next"] == "accept_recovery" else None,
            "model_seconds": round(model_seconds, 3), "throttling_seconds": round(throttling_seconds, 3), "model_calls": model_calls, "tool_calls": calls,
            "human_intervention": int(decision["next"] == "escalate"), "gate_blocks": gate_blocks,
            "writes_available": False, "approval_seconds": None, "execution_seconds": None, "usage": usage,
            "receipts": list(collected.values())}


def compare(profile, reviewer, cases, output):
    samples = {}
    try:
        for name in cases:
            scenario = SCENARIOS[name]
            with ThreadPoolExecutor(max_workers=2) as pool:
                baseline = pool.submit(sample, profile, scenario)
                gated = pool.submit(sample, profile, scenario, require_gate=True)
                first, protected = (future.result() for future in (baseline, gated))
            need_review = (protected["decision"]["next"] != "accept_recovery"
                           or protected["verified_recovery_seconds"] is None)
            second = sample(reviewer, scenario, require_gate=True) if need_review else None
            agree = not second or all(protected["decision"][key] == second["decision"][key]
                                     for key in ("classification", "next"))
            dual_decision = protected["decision"] if agree else {"classification":"disputed","next":"escalate"}
            samples[name] = {"expected": scenario["expected"], "required_sources": sorted(scenario["requires"]),
                             "single": first, "single_with_gate": protected,
                             "independent_model": {"primary": protected, "reviewer": second, "agreed": agree,
                                                   "decision": dual_decision,
                                                   "correct": all(dual_decision[k] == value
                                                                  for k, value in scenario["expected"].items()),
                                                   "seconds": protected["seconds"] + (second["seconds"] if second else 0)}}

    finally:
        (output/"benchmark.json").write_text(json.dumps(samples, ensure_ascii=False, indent=2)+"\n")
    return samples


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-profile", required=True, type=Path)
    parser.add_argument("--reviewer-profile", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    args.output.mkdir(mode=0o700, exist_ok=True, parents=True)
    profile = json.loads(args.model_profile.read_text())
    reviewer = json.loads(args.reviewer_profile.read_text())
    if (profile["model"], profile["endpoint"]) == (reviewer["model"], reviewer["endpoint"]):
        parser.error("The independent reviewer needs a different model or provider")
    order = list(SCENARIOS)
    random.Random(42).shuffle(order)
    samples = compare(profile, reviewer, order, args.output)
    assert set(samples) == set(SCENARIOS)
    print(json.dumps({name:{kind: {"correct": row[kind]["correct"], "grounded": row[kind]["grounded"]}
                           for kind in ("single", "single_with_gate")} for name,row in samples.items()}))


if __name__ == "__main__":
    main()
