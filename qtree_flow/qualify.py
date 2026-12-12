"""Invoke explicitly on a private test account. No fleet or machine names in the workflow."""

import argparse
import asyncio
import json
import time
from collections import Counter

from . import Engine
from .webos import action, discover, launcher


def copies(n=100):
    return dict(
        schema=1,
        version=1,
        name="independent-copies",
        root=dict(
            op="sequence",
            steps=[
                dict(
                    op="map",
                    items=[f"{i:02d}" for i in range(n)],
                    body=dict(
                        op="task",
                        use="generate",
                        max_cc=200,
                        input=dict(
                            prompt={
                                "text": [
                                    "Copy the following two digits exactly. Reply only with those digits, including any leading zero.\n",
                                    {"$": "item"},
                                ]
                            },
                            max_tokens=5,
                        ),
                        validate={"exact": {"$": "item"}},
                    ),
                ),
                dict(op="fanin", collect="values"),
            ],
        ),
    )


async def main():
    p = argparse.ArgumentParser()
    p.add_argument("directory")
    p.add_argument("--workers", nargs="+", required=True)
    p.add_argument("--limit", type=int, required=True)
    p.add_argument("--count", type=int, choices=range(1, 101), default=100, metavar="N")
    p.add_argument(
        "--live", action="store_true", help="Approve paid synthetic generation"
    )
    p.add_argument("--resume")
    args = p.parse_args()
    q = launcher()
    with Engine(
        args.directory, workers=discover(q), actions={"generate": action(q)}
    ) as e:
        if args.resume:
            row = e.j.run(args.resume)
            if (
                row["spec"] != copies(args.count)
                or row["scope"]["limit"] != args.limit
                or set(args.workers) != {w["id"] for w in row["scope"]["workers"]}
            ):
                p.error("Resume requires the same fixture, workers and concurrency")
        else:
            row = e.preview(copies(args.count), workers=args.workers, limit=args.limit)
        rid = row["rid"]
        print(
            json.dumps(
                dict(
                    rid=rid,
                    definition=row["definition"],
                    workers=args.workers,
                    tasks=args.count,
                    max_cc_each=200,
                )
            ),
            flush=True,
        )
        if not args.live:
            return
        if row["state"] == "preview":
            e.approve(rid, row["proof"])
        elif row["state"] == "paused":
            e.control(rid, "resume")
        start = time.monotonic()
        await e.run(rid)
        r = e.inspect(rid)
        a = r["attempts"]
        counts = Counter(x["worker"] for x in a)
        failures = [
            (x["path"], x["state"], x["reason"], x["checkpoint"])
            for x in a
            if x["state"] != "success"
        ]
        print(
            json.dumps(
                dict(
                    state=r["state"],
                    cc=r["charged"],
                    workers=counts,
                    errors=failures[:3],
                    seconds=round(time.monotonic() - start, 3),
                )
            ),
            flush=True,
        )
        assert r["state"] == "completed" and not failures and not r["reserved"]
        assert len(a) == len({x["path"] for x in a}) == len(r["receipts"]) == args.count
        assert len({x["checkpoint"]["thread"] for x in a}) == args.count
        assert [f"{i:02d}" for i in range(args.count)] == r["result"]["value"]
        assert sum(x["cost"] for x in a) == r["charged"]
        if args.limit == 1:
            assert all(x["finish"] <= y["start"] for x, y in zip(a, a[1:]))
        if len(args.workers) > 1:
            assert len(counts) > 1


if __name__ == "__main__":
    asyncio.run(main())
