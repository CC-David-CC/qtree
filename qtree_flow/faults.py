"""Opt-in paid fault injection on a synthetic WebOS request. Use a new, private test directory."""

import argparse
import asyncio
import json
import os
import subprocess
import sys
from pathlib import Path

from . import Engine
from .qualify import copies
from .webos import action, discover, launcher


async def child(directory, workers):
    q = launcher()
    adapter = action(q)
    execute = adapter.execute

    def interruption(call, data):
        result = execute(call, data)
        if result.success:
            # The external job is done. Lose the worker and the coordinator
            # before they can save a local settlement or release capacity.
            os._exit(91)
        return result

    adapter.execute = interruption
    with Engine(directory, workers=discover(q), actions={"generate": adapter}) as e:
        await e.execute(copies(2), workers=workers, limit=1)


async def recover(directory):
    q = launcher()
    with Engine(directory, workers=discover(q), actions={"generate": action(q)}) as e:
        (run,) = e.j.db.execute("SELECT rid FROM runs")
        rid = run[0]
        (unfinished,) = e.j.unsettled(rid)
        assert unfinished["ceiling"] == e.j.run(rid)["reserved"] == 200
        a = e.j.run(rid)
        assert a["charged"] == 0 and a["state"] == "running"
        r = await e.run(rid)
        assert r["state"] == "completed" and r["result"]["value"] == ["00", "01"]
        row = e.inspect(rid)
        assert (
            row["reserved"] == 0 and len(row["attempts"]) == len(row["receipts"]) == 2
        )
        assert row["attempts"][0]["id"] == unfinished["id"]
        assert [x["event"] for x in row["events"]].count("recover") == 1
        first = e.j.attempts(rid, "root/0/0")[0]
        # Deliver the same receipt twice to the journal.
        e.j.settle(first, first["owner"], json.loads(first["result"]))
        assert e.j.run(rid)["charged"] == r["charged"]
        assert all(
            x["body"]["requests"] == x["body"]["completed"] == 1
            for x in row["receipts"]
        )
        return dict(
            state=r["state"],
            cc=r["charged"],
            attempts=len(row["attempts"]),
            reserved=r["reserved"],
        )


def main():
    p = argparse.ArgumentParser()
    p.add_argument("directory", type=Path)
    p.add_argument("--workers", nargs="+", required=True)
    p.add_argument(
        "--live",
        action="store_true",
        required=True,
        help="Approve two paid requests capped at 200 CC each",
    )
    p.add_argument("--interrupt", action="store_true", help=argparse.SUPPRESS)
    args = p.parse_args()
    if args.interrupt:
        asyncio.run(child(args.directory, args.workers))
    else:
        if args.directory.exists():
            p.error("Choose a fresh test directory")
        status = subprocess.run(
            [sys.executable, "-m", "qtree_flow.faults", *sys.argv[1:], "--interrupt"]
        )
        if status.returncode != 91:
            sys.exit("Injection failed. Inspect the private journal.")
        print(json.dumps(asyncio.run(recover(args.directory))))


if __name__ == "__main__":
    main()
