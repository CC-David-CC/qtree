"""Offline replay of selection, dispatch, recovery and verification from recorded data."""

from qtree_flow import Corrupt, Worker
from qtree_flow.audit import audit
from qtree_flow.policies import canonical, digest

from .core import (
    VERSION,
    assignment,
    compile_flow,
    order,
    selected_recipe,
    summary,
    transition,
)
from .gates import judge
from .registry import Registry


def same(left, right, label):
    if canonical(left) != canonical(right):
        raise Corrupt("Replay mismatch: " + label)


def replay_selection(ctx, inputs, inventory):
    registry = Registry(ctx["registry"].values())
    same(registry.items, ctx["registry"], "recipe version")
    workers = [Worker(**w) for w in inventory]
    sel = ctx["selection"]
    computed = registry.select(
        sel["category"],
        inputs,
        workers,
        explicit=sel["explicit"],
        releases=sel["releases"],
    )
    same(computed, sel, "selection")
    return workers


def replay(j, rid):
    with j.tx():
        row = j.inspect(rid)
        signals = {
            key: j.signal(rid, key)[0]
            for (key,) in j.db.execute("SELECT key FROM signals WHERE rid=?", (rid,))
        }
    ctx = row["scope"]["context"]
    if not ctx or ctx.get("harness") != VERSION:
        raise ValueError("Unsupported harness ABI")
    accounting = audit(j, rid)
    if not accounting["settled"] or row["state"] not in (
        "completed",
        "failed",
        "paused",
    ):
        raise ValueError("Replay requires a settled, stopped run")
    inputs = row["inputs"]["payload"]
    pool = replay_selection(ctx, inputs, ctx["inventory"])
    recipe = selected_recipe(ctx)
    workers = order(recipe, ctx["selection"]["selected"], pool)
    same(workers, ctx["order"], "placement")
    same(
        sorted([w.public() for w in pool if w.id in workers], key=lambda w: w["id"]),
        [w for w in row["scope"]["workers"] if w["id"] in workers],
        "approved inventory",
    )
    spec = compile_flow(recipe, workers)
    if (
        ctx["backend"] == "python"
        and row["scope"]["actions"]["generate"]["version"] == "reference-1"
    ):
        spec["budget_cc"] = 0
    same(spec, row["spec"], "compiled graph")
    decisions = {(d["path"], d["kind"]): d["body"] for d in row["decisions"]}
    nodes = {n["path"]: n["record"] for n in row["nodes"]}
    attempts = {a["path"]: a for a in row["attempts"]}
    x = recipe["execution"]
    trace = []
    prior = None
    verified = True
    for i, stage in enumerate(recipe["stages"]):
        path = f"root/stage{i}"
        reason = "initial"
        for r in range(x["rounds"]):
            root = f"{path}/{r}-r{r}"
            records = []
            for copy in range(x["copies"]):
                location = f"{root}/answers/answer{copy}"
                item = nodes.get(location)
                if not item:
                    verified = False
                    break
                attempt = attempts.pop(location, None)
                if attempt:
                    same(
                        attempt["worker"],
                        assignment(recipe, workers, r, copy),
                        "worker",
                    )
                    same(attempt["action"], "generate", "operation")
                    if attempt["ceiling"] > x["max_cc"]:
                        raise Corrupt("Unapproved cost")
                    expected = dict(
                        stage=stage["template"],
                        inputs=inputs,
                        prior=prior,
                        index=i,
                        round=r,
                        copy=copy,
                        instruction=stage.get("instruction", ""),
                        strategy=reason,
                        preparation=x.get("preparation", "cold"),
                        prompt=x.get("prompt", "plain"),
                    )
                    same(j.read_artifact(attempt["input_hash"]), expected, "request")
                    for field, val in attempt["result"].items():
                        same(item[field], val, "attempt " + field)
                elif item["state"] not in ("budget", "unavailable"):
                    raise Corrupt("Missing worker attempt")
                records.append(item)
            if not verified:
                break
            data = dict(
                stage=stage,
                inputs=inputs,
                prior=prior,
                agreement=x["agreement"],
                records=records,
            )
            check = attempts.pop(root + "/check", None)
            if (
                not check
                or check["action"] != "judge"
                or check["worker"] != "harness-control"
            ):
                raise Corrupt("Missing gate")
            same(j.read_artifact(check["input_hash"]), data, "gate inputs")
            finding = judge(data)
            same(check["result"]["value"], finding, "gate output")
            same(nodes[root + "/check"]["value"], finding, "gate record")
            target = transition(recipe, finding, r, workers)
            saved = decisions.get((path, "transition-" + str(r)), {})
            same(
                [saved.get("source"), saved.get("target"), saved.get("outcome")],
                [f"r{r}", target, "success"],
                "state transition",
            )
            trace.append(
                dict(
                    stage=i,
                    round=r,
                    workers=[v.get("worker") for v in records],
                    result=finding,
                    next=target,
                    cc=sum(v["cc"] for v in records),
                )
            )
            if target == "$done":
                prior = finding["value"]
                if stage["gates"].get("human"):
                    key = f"stage{i}Approval"
                    verified = signals.get(key) == "true"
                    trace.append(dict(human=signals.get(key)))
                break
            if not target.startswith("r") or target == "review":
                verified = False
                break
            reason = finding["reason"]
        if not verified:
            break
    if attempts:
        raise Corrupt("Unexplained operations")
    same(verified, row["state"] == "completed", "acceptance")
    if verified:
        same(row["result"]["value"], finding, "final result")
    outcome = summary(j, rid)
    return dict(
        status=outcome["status"],
        value=outcome["value"],
        decision_hash=digest([ctx["selection"], trace]),
        accounting=accounting,
        trace=trace,
        new_cc=0,
    )
