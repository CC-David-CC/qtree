"""Score a terminal pilot from its journal, then check every delivered Git object.

The held-out targets are consumed only here, after the run. Neither the project
profile nor the planner imports this module. Aggregate output omits machine paths,
run IDs, model replies, thread IDs and the contents of the worktrees.
"""

import argparse
import json

import team_workflows as api
from benchmarks.phase14.verify import verify
from qtree_code.assembly import dependencies

from . import numbers, projects

TARGETS = {
    numbers.PROJECT: {
        "sequence": "numbers/maker.py",
        "flag": "numbers/numbers_cli.py",
        "usage": "numbers/USAGE.md",
    },
    projects.PROJECT: {
        "evidence": "engine/qtree_code/run_card.py",
        "display": "client/qcodex/project_card.py",
    },
}


def score(rid):
    trace = api.dispatch("inspect", rid=rid)
    ctx = trace["scope"]["context"]
    if not ctx.get("auto") or ctx["project"] not in TARGETS:
        raise ValueError("Select an automatic pilot")
    pins = {
        numbers.PROJECT: numbers.BASE,
        projects.PROJECT: projects.BASE,
        projects.CLIENT: projects.CLIENT_BASE,
    }
    if any(m["base"] != pins.get(m["project"]) for m in ctx["members"].values()):
        raise ValueError("Unexpected pilot revision")
    row = verify(rid)
    expected = TARGETS[ctx["project"]]
    attempts = trace["attempts"]

    def completed(action):
        return [
            a["result"]["value"]
            for a in attempts
            if a["action"] == action and a["result"] and a["result"]["success"]
        ]

    plans = completed("seal")
    parts = plans[0]["parts"] if plans else []
    locations = {p["id"]: p["repo"] + "/" + p["path"] for p in parts}
    by_goal = {k: locations[p["id"]] for p in parts for k in p["covers"]}
    wanted = set(expected.values())
    chosen = set(locations.values())
    deps = dependencies(parts)
    order = {(locations[k], locations[d]) for k, after in deps.items() for d in after}
    required = {
        (expected[k], expected[d])
        for k, d in (
            [("flag", "sequence"), ("usage", "flag"), ("usage", "sequence")]
            if ctx["project"] == numbers.PROJECT
            else []
        )
    }
    calls = [a for a in attempts if a["action"] == "generate"]
    seal = next(
        (
            a["finish"]
            for a in attempts
            if a["action"] == "seal" and a["result"] and a["result"]["success"]
        ),
        None,
    )
    planning = [a for a in calls if seal is None or a["start"] < seal]
    if (
        sum(a["cost"] for a in calls) != row["cc"]
        or trace["reserved"]
        or trace["charged"] > trace["budget"]
    ):
        raise ValueError("Ledger mismatch")
    row.update(
        planner=ctx["auto"],
        strategy=ctx["strategy"],
        planning_calls=len(planning),
        writing_calls=len(calls) - len(planning),
        planning_cc=sum(a["cost"] for a in planning),
        invalid_plans=sum(x.get("valid") is False for x in completed("interpret")),
        read_batches=sum(x.get("done") is False for x in completed("interpret")),
        approvals=sum(e["event"] == "approve" for e in trace["events"]),
        decisions=sum(e["event"] == "signal" for e in trace["events"]),
        file_count=len(chosen),
        expected_files=len(wanted),
        correct_files=len(chosen & wanted),
        extra_files=len(chosen - wanted),
        missed_files=len(wanted - chosen),
        correct_assignments=sum(by_goal.get(k) == path for k, path in expected.items()),
        file_precision=round(len(chosen & wanted) / len(chosen), 3) if chosen else None,
        file_recall=round(len(chosen & wanted) / len(wanted), 3),
        missing_prerequisites=len(required - order),
        dependencies=len(order),
        checks=sum(row.get(k, 0) for k in ("regressions", "assignments", "joined")),
        passed=row["state"] == "completed"
        and by_goal == expected
        and not required - order,
    )
    return row


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", nargs="+")
    for rid in parser.parse_args().runs:
        print(json.dumps(score(rid)), flush=True)


if __name__ == "__main__":
    main()
