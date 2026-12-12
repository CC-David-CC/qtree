"""Preview and execute one fixed batch, in descending difficulty, on a trusted home."""

import argparse
import asyncio
import json
import os
from pathlib import Path

import team_store as db
from qtree_flow import webos
from qtree_flow.audit import audit
from qtree_flow.policies import canonical, digest

from .fixture import BASE, isolate
from .flow import BUDGET, LEVELS, PROJECT, Trial, definition

ROOT = Path(__file__).resolve().parents[2]


def version():
    sources = [
        p
        for folder in (
            ROOT,
            ROOT / "qtree_code",
            ROOT / "qtree_flow",
            ROOT / "qtree_harness",
            Path(__file__).parent,
        )
        for p in folder.glob("*.py")
        if not p.name.startswith("test_")
    ]
    return digest({str(p.relative_to(ROOT)): p.read_text() for p in sources})


def pool(name):
    q = webos.launcher()
    available = {w.id: w for w in webos.discover(q)}
    if name not in available:
        raise ValueError("Select a discovered, enrolled GPU")
    return q, available[name]


def preview(root, source, name):
    q, worker = pool(name)
    root.mkdir(mode=0o700, parents=True)
    protocol = version()
    trials = []
    for level in LEVELS:
        folder = root / str(level)
        folder.mkdir(mode=0o700)
        repo = folder / "source"
        isolate(source, repo)
        instance = Trial(repo, level)
        with instance.engine(
            folder / "journal", worker, webos.action(q), protocol
        ) as engine:
            r = engine.preview(
                definition(),
                project=PROJECT,
                context=dict(level=level, base=BASE, protocol=protocol),
            )
            trials.append(dict(level=level, rid=r["rid"], proof=r["proof"]))
    batch = dict(
        worker=worker.public(),
        protocol=protocol,
        trials=trials,
        base=BASE,
        max_cc=BUDGET * len(LEVELS),
    )
    (root / "batch.json").write_text(canonical(batch))
    print(json.dumps(dict(batch, approve=digest(batch)), indent=2))


async def execute(root, proof):
    batch = json.loads((root / "batch.json").read_text())
    if (
        digest(batch) != proof
        or batch["protocol"] != version()
        or batch["base"] != BASE
        or [x["level"] for x in batch["trials"]] != list(LEVELS)
    ):
        raise ValueError("Review a matching, unchanged batch")
    q, worker = pool(batch["worker"]["id"])
    if worker.public() != batch["worker"]:
        raise ValueError("Worker or rate changed")
    for item in batch["trials"]:
        level, rid = item["level"], item["rid"]
        folder = root / str(level)
        db.ROOT = folder
        instance = Trial(folder / "source", level)
        with instance.engine(
            folder / "journal", worker, webos.action(q), batch["protocol"]
        ) as engine:
            row = engine.j.run(rid)
            if (
                row["proof"] != item["proof"]
                or row["scope"]["context"]["level"] != level
            ):
                raise ValueError("Trial does not match preview")
            if row["state"] == "preview":
                engine.approve(rid, item["proof"])
            await engine.run(rid)
            trace = engine.inspect(rid)
            (root / f"level{level}.trace").write_text(canonical(trace))
            receipt = audit(engine.j, rid, usage=q.turn_usage)
            (root / f"level{level}.audit").write_text(canonical(receipt))
            if not receipt["settled"] or trace["state"] != "completed":
                raise ValueError(
                    "Inspect unsettled or interrupted run before proceeding"
                )
            print(
                json.dumps(
                    dict(
                        level=level,
                        status=trace["result"]["value"]["status"],
                        charged=receipt["charged"],
                        matched=receipt["matched_turns"],
                    )
                ),
                flush=True,
            )


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action", required=True)
    start = sub.add_parser("preview")
    start.add_argument("source", type=Path)
    start.add_argument("worker")
    start.add_argument("root", type=Path)
    run = sub.add_parser("run")
    run.add_argument("root", type=Path)
    run.add_argument("--approve", required=True)
    args = parser.parse_args()
    if args.action == "preview":
        preview(args.root.resolve(), args.source, args.worker)
    else:
        asyncio.run(execute(args.root.resolve(strict=True), args.approve))


if __name__ == "__main__":
    main()
