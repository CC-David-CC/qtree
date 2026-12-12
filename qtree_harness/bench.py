"""Reproducible offline trials. Ground truth and fault schedules never enter a prompt."""

import tempfile
import time
from collections import Counter
from copy import deepcopy
from dataclasses import replace
from pathlib import Path

from qtree_flow import Journal
from qtree_flow.policies import canonical, digest

from .core import Harness
from .registry import ROOT, Registry, strict_json
from .replay import replay
from .workers import Simulation


def dataset(split):
    if split not in ("development", "qualification"):
        raise ValueError("Unknown benchmark split")
    doc = strict_json((ROOT / (split + ".json")).read_text())
    if (
        doc["version"] != 1
        or doc["split"] != split
        or len({c["id"] for c in doc["cases"]}) != len(doc["cases"])
    ):
        raise ValueError("Invalid dataset")
    return doc


def ratio(n, d):
    return round(n / d, 6) if d else None


def metrics(rows):
    rows = list(rows)
    if not rows:
        raise ValueError("Empty benchmark")
    count = len(rows)
    positives = sum(r["expected"] == "verified" for r in rows)
    recoveries = [r for r in rows if r["recovery"]]

    def total(key):
        return sum(r[key] for r in rows)

    return dict(
        cases=count,
        correctness=ratio(total("correct"), count),
        false_acceptance=ratio(
            sum(
                r["actual"] == "verified" and r["expected"] != "verified" for r in rows
            ),
            count - positives,
        ),
        wrong_verified=sum(
            r["actual"] == "verified" and not r["correct"] for r in rows
        ),
        false_rejection=ratio(
            sum(
                r["expected"] == "verified" and r["actual"] != "verified" for r in rows
            ),
            positives,
        ),
        evidence_coverage=ratio(total("evidence"), total("accepted")),
        completion=ratio(total("finished"), count),
        recovery_success=ratio(sum(r["correct"] for r in recoveries), len(recoveries)),
        retry_frequency=ratio(sum(r["retries"] > 0 for r in rows), count),
        human_frequency=ratio(total("human"), count),
        cc=total("cc"),
        reserved=total("reserved"),
        execution_ms=round(total("ms"), 3),
        checkpoint_reuse=ratio(total("hits"), total("calls")),
        resource_utilization=ratio(total("busy"), total("capacity_ms")),
        failure_origins=dict(Counter(r["origin"] for r in rows if r["origin"])),
        workers=dict(sum((Counter(r["workers"]) for r in rows), Counter())),
        worker_baselines={
            w: dict(
                attempts=sum(r["workers"].get(w, 0) for r in rows),
                checked=sum(r["checked"].get(w, 0) for r in rows),
                valid=sum(r["valid"].get(w, 0) for r in rows),
                cc=sum(r["spend"].get(w, 0) for r in rows),
            )
            for w in sorted({w for r in rows for w in r["workers"]})
        },
    )


def diagnose(r, faults):
    # Known injected causes, or the first boundary that failed its contract.
    if r["actual"] == "ineligible":
        return "application" if r.get("schema") else "scheduler"
    if not r["correct"] and r["actual"] == "verified":
        return "validator"
    if faults & {"network", "billing", "uncertain", "failure", "unavailable"}:
        return "infrastructure"
    if "malformed" in faults:
        return "prompt/format"
    if faults:
        return "model"
    if not r["correct"]:
        return "workflow"
    return None


async def trial(case, recipe, sim, processors, directory):
    payload = deepcopy(case["inputs"])
    if case.get("repeat"):
        payload["source"] = (
            "user=previous synthetic observation\n" * case["repeat"] + payload["source"]
        )
    sim = replace(sim, faults=case["faults"])
    workers = sim.pool(processors)
    recipes = [recipe]
    if case.get("ambiguous"):
        recipes.append(dict(recipe, id="other"))
    h = Harness(
        directory,
        registry=Registry(recipes),
        workers=workers,
        action=sim.action(),
        backend="simulation",
        settings=vars(sim),
    )
    start = time.monotonic()
    ticket = h.preview(recipe["category"], payload)
    result = dict(
        id=case["id"],
        recipe=recipe["id"],
        actual=ticket["state"],
        expected=case["status"],
        accepted=False,
        evidence=False,
        finished=False,
        human=False,
        recovery=bool(case["faults"]) and case["status"] == "verified",
        cc=0,
        reserved=0,
        hits=0,
        calls=0,
        busy=0,
        capacity_ms=0,
        retries=0,
        workers={},
        checked={},
        valid={},
        spend={},
        trace=None,
        value=None,
    )
    if "rid" in ticket:
        rid = ticket["rid"]
        h.approve(rid, ticket["proof"])
        row = await h.run(rid)
        if "billing" in case["faults"].values() and row["state"] == "paused":
            h.control(rid, "resume")
            row = await h.run(rid)
        result["ms"] = (time.monotonic() - start) * 1000
        with Journal(directory) as j:
            trace = j.inspect(rid)
            pending = bool(j.unsettled(rid))
            if pending:
                result["trace"] = digest(
                    [
                        [a["path"], a["worker"], a["state"], a["ceiling"]]
                        for a in sorted(trace["attempts"], key=lambda a: a["path"])
                    ]
                )
                if case["faults"].get("0.0.0") == "uncertain" and not row[
                    "reason"
                ].startswith("reconcile:"):
                    raise ValueError("Uncertain billing must stay blocked")
            if not pending:
                result["trace"] = replay(j, rid)["decision_hash"]
            elif row["state"] != "paused":
                raise ValueError("Lost a pending operation")
        status = h.result(rid)
        attempts = [a for a in trace["attempts"] if a["action"] == "generate"]
        gates = [
            a["result"]["value"] for a in trace["attempts"] if a["action"] == "judge"
        ]
        cap = min(recipe["execution"]["concurrency"], sum(w.slots for w in workers))
        result.update(
            actual=status["status"],
            value=status["value"],
            accepted=status["status"] == "verified",
            evidence=bool(
                status["status"] == "verified"
                and gates
                and all(
                    any(
                        e.get("checks") and e["reason"] == "accepted"
                        for e in g["evaluations"]
                    )
                    for g in gates
                    if g["status"] == "verified"
                )
            ),
            finished=row["state"] in ("completed", "failed"),
            human=(row["reason"] or "").startswith("signal:"),
            cc=row["charged"],
            reserved=row["reserved"],
            calls=len(attempts),
            workers=dict(Counter(a["worker"] for a in attempts)),
            valid=dict(
                Counter(
                    e["worker"]
                    for g in gates
                    for e in g["evaluations"]
                    if e["reason"] == "accepted"
                )
            ),
            checked=dict(
                Counter(
                    e["worker"] for g in gates for e in g["evaluations"] if e["worker"]
                )
            ),
            spend={
                w.id: sum((a["cost"] or 0) for a in attempts if a["worker"] == w.id)
                for w in workers
            },
            hits=sum(
                (a["result"] or {}).get("info", {}).get("cache_hit", False)
                for a in attempts
            ),
            busy=sum(
                1000 * (a["finish"] - a["start"]) for a in attempts if a["finish"]
            ),
            capacity_ms=cap * result["ms"],
            retries=sum(
                "transition-" in d["kind"]
                and d["body"]["target"][0:1] == "r"
                and d["body"]["target"] != "review"
                for d in trace["decisions"]
            ),
        )
    else:
        result.update(
            human=ticket["state"] == "human",
            schema="input schema" in ticket["selection"]["options"][0]["reasons"],
            trace=ticket["record"],
            ms=(time.monotonic() - start) * 1000,
        )
    value = result.pop("value")
    result["correct"] = result["actual"] == case["status"] and canonical(
        value
    ) == canonical(case["expected"])
    if "uncertain" in case["faults"].values():
        result["correct"] &= (
            result["reserved"] == sim.cc
            and "rid" in ticket
            and row["state"] == "paused"
        )
    result["origin"] = diagnose(result, set(case["faults"].values()))
    return result


async def benchmark(
    split="development",
    *,
    recipe=None,
    sim=None,
    processors=("cpu", "cpu", "gpu", "gpu"),
    directory=None,
):
    doc = dataset(split)
    registry = Registry()
    sim = sim or Simulation()
    rows = []
    with tempfile.TemporaryDirectory() as folder:
        if directory:
            Path(directory).mkdir(mode=0o700, exist_ok=True, parents=True)
            folder = tempfile.mkdtemp(dir=Path(directory), prefix="bench-")
        for case in doc["cases"]:
            if recipe and case["recipe"].split("@")[0] != recipe["id"]:
                continue
            target = recipe or registry.items[case["recipe"]]
            # Pending charges and capacities in one case must never affect another.
            path = Path(folder) / case["id"]
            rows.append(await trial(case, target, sim, processors, path))
    return dict(
        split=split,
        version=1,
        dataset=digest(doc),
        definition=digest(recipe or registry.items),
        profile=vars(sim),
        processors=processors,
        metrics=metrics(rows),
        cases=rows,
        templates={
            k: metrics(r for r in rows if r["recipe"] == k)
            for k in sorted({r["recipe"] for r in rows})
        },
    )


async def compare(variants, *, recipe=None, split="development", sim=None):
    """One changed parameter per trial. Compare to a common control."""
    base = recipe or Registry().items["addition@1"]
    sim = sim or Simulation(delay_ms=2, jitter_ms=1, cache_misses=(0,))
    pool = ("cpu", "cpu", "gpu", "gpu")
    result = []
    for variation in [{}, *variants]:
        if variation and len(variation) != 1:
            raise ValueError("Change one factor per trial")
        target = deepcopy(base)
        conf = sim
        processors = pool
        for k, v in variation.items():
            if k == "processors":
                if (
                    not isinstance(v, list)
                    or not v
                    or any(p not in ("cpu", "gpu") for p in v)
                ):
                    raise ValueError("Invalid test pool")
                processors = tuple(v)
            elif k == "definition":
                target = v
                if target["id"] != base["id"]:
                    raise ValueError("Compare the same workload")
            elif k in (
                "model",
                "cache",
                "quality",
                "delay_ms",
                "jitter_ms",
                "cc",
                "slots",
                "memory",
                "disk",
                "offline",
            ):
                conf = replace(sim, **{k: v})
            elif k in (
                "copies",
                "agreement",
                "concurrency",
                "prompt",
                "preparation",
                "placement",
                "rounds",
            ):
                target["execution"][k] = v
            else:
                raise ValueError("Unknown experiment axis")
        report = await benchmark(split, recipe=target, sim=conf, processors=processors)
        values = report["metrics"]
        control = result[0]["metrics"] if result else values
        delta = {
            k: round(val - control[k], 6)
            for k, val in values.items()
            if type(val) in (int, float) and control[k] is not None
        }
        result.append(
            dict(
                change=variation,
                metrics=values,
                delta=delta,
                definition=report["definition"],
                dataset=report["dataset"],
            )
        )
    return result
