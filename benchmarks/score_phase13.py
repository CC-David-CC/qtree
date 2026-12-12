"""Export aggregate counters only. Raw traces, prompts, run IDs and approvals stay private."""

import argparse
import json
from pathlib import Path

from qtree_flow.policies import digest

from .phase13 import fixture as f
from .phase13.flow import LEVELS

TASKS = (
    "Specified line and solution",
    "Known function and failing test",
    "Failing test without target",
    "Complaint without failing test",
    "Multi-file feature decomposition",
    "Multi-repository feature",
    "End-to-end business workflow",
    "Independent discovery and prioritization",
)


def metrics(trace, turns):
    if (
        trace["state"] not in ("completed", "failed")
        or trace["reserved"]
        or trace["scope"]["simulate"]
    ):
        raise ValueError("Need settled live trial")
    if trace["scope"]["context"]["base"] != f.BASE:
        raise ValueError("Wrong fixture")
    events = trace["events"]
    approvals = [e["at"] for e in events if e["event"] == "approve"]
    if len(approvals) != 1 or events[-1]["event"] != trace["state"]:
        raise ValueError("Missing timestamps")
    receipts = {r["attempt"]: r for r in trace["receipts"]}
    charged = calls = restored = 0
    for a in trace["attempts"]:
        if a["action"] != "generate":
            continue
        r = receipts[a["id"]]
        b = r["body"]
        if (
            a["id"] in turns
            or b["turn"] != a["id"]
            or b["workers"] != [a["worker"]]
            or b["requests"] != 1
            or b["pending"]
            or b["completed"] != 1
            or b["cc"] != r["cost"]
            or b["cc"] != a["cost"]
            or r["digest"] != digest(a["result"])
        ):
            raise ValueError("Inconsistent generation receipt")
        turns.add(a["id"])
        charged += b["cc"]
        calls += 1
        restored += sum(b[k] for k in ("host_ram", "resident", "local_disk"))
    if charged != trace["charged"] or not calls:
        raise ValueError("Unaccounted charges")
    value = trace["result"]["value"]
    status = value["status"]
    if status not in {
        "verified",
        "rejected",
        "invalid",
        "unreproduced",
        "outside_scope",
        "false_accept",
        "unresolved",
    }:
        raise ValueError("Unknown outcome")
    ok = status == "verified"
    if ok and not (
        trace["state"] == "completed" and value.get("branch") and value.get("commit")
    ):
        raise ValueError("Missing delivery")
    return dict(
        outcome=status,
        trials=1,
        successes=int(ok),
        success_rate=float(ok),
        elapsed_ms=round((events[-1]["at"] - approvals[0]) * 1000),
        cc=charged,
        calls=calls,
        reused_tokens=restored,
        human_signals=sum(e["event"] == "signal" for e in events),
    )


def blind(trace):
    value = trace["result"]["value"]
    before = next(
        a["result"]["value"] for a in trace["attempts"] if a["action"] == "open"
    )
    if not (
        before["baseline"]["passed"]
        and f.red(before["visible"])
        and f.red(before["hidden"][:3])
        and f.red(before["controls"][:3])
    ):
        raise ValueError("Invalid starting point")
    suite = value.get("suite")
    audit = value.get("controls")
    if value["status"] in ("verified", "false_accept"):
        if not (
            suite
            and suite["passed"]
            and suite["tests"] == 69
            and f.green(value["visible"])
            and len(value["hidden"]) == 4
            and f.green(value["hidden"])
            and audit
            and len(audit) == 4
            and f.green(audit) == (value["status"] == "verified")
        ):
            raise ValueError("Missing behavioral evidence")
    return dict(
        regression_suites=int(bool(suite)),
        regressions=int(not suite["passed"]) if suite else None,
        assessed=int(bool(audit)),
        false_accepts=int(not f.green(audit)) if audit else None,
    )


def report(root, prior=None):
    def load(name):
        return json.loads((root / name).read_text())

    batch = load("batch.json")
    if [t["level"] for t in batch["trials"]] != list(LEVELS):
        raise ValueError("Wrong trial order")
    turns = set()
    rows = [
        dict(
            level=i,
            task=task,
            trials=0,
            successes=None,
            success_rate=None,
            outcome="untested",
            elapsed_ms=None,
            cc=None,
            human_signals=None,
            regression_suites=0,
            regressions=None,
            assessed=0,
            false_accepts=None,
        )
        for i, task in enumerate(TASKS, 1)
    ]
    if prior:
        reference = json.loads(prior.read_text())
        suite = reference["result"]["value"]["suite"]
        if len(suite) != 1 or not suite[0]["passed"] or suite[0]["tests"] != 70:
            raise ValueError("Wrong guided comparator")
        rows[0].update(metrics(reference, turns), regression_suites=1, regressions=0)
    for trial in batch["trials"]:
        level = trial["level"]
        trace = load(f"level{level}.trace")
        receipt = load(f"level{level}.audit")
        stats = metrics(trace, turns)
        ctx = trace["scope"]["context"]
        if (
            ctx["level"] != level
            or ctx["protocol"] != batch["protocol"]
            or trace["proof"] != trial["proof"]
            or trace["rid"] != trial["rid"]
            or receipt["rid"] != trace["rid"]
            or not receipt["settled"]
            or receipt["matched_turns"] != stats["calls"]
            or receipt["charged"] != stats["cc"]
        ):
            raise ValueError("Mismatched trial or audit")
        rows[level - 1].update(stats, **blind(trace))
    return dict(
        schema=1,
        levels=rows,
        blind_cc=sum(rows[i - 1]["cc"] for i in LEVELS),
        blind_calls=sum(rows[i - 1]["calls"] for i in LEVELS),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("batch", type=Path)
    parser.add_argument("--prior", type=Path)
    args = parser.parse_args()
    print(json.dumps(report(args.batch, args.prior), indent=2))
