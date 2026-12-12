"""Repeatable offline scale exercise. Require real coroutine overlap, even on one host."""

import argparse
import asyncio
import json
import time

from . import Action, Engine, Worker


async def exercise(directory, n=4096, limit=2048):
    if not 0 < limit <= n < 100000:
        raise ValueError("Use 0 < concurrency <= tasks < 100000")
    started = time.monotonic()
    active = peak = 0
    barrier = asyncio.Event()
    ids = set()

    async def hold(c, x):
        nonlocal active, peak
        if c.id in ids:
            raise ValueError("Duplicate attempt")
        ids.add(c.id)
        active += 1
        peak = max(peak, active)
        if active >= limit:
            barrier.set()
        await asyncio.wait_for(barrier.wait(), 600)
        active -= 1
        return x

    def forbidden(*args):
        raise AssertionError("Simulation used a live action")

    with Engine(
        directory,
        workers=[Worker("simulation", limit)],
        actions={"hold": Action(forbidden, simulated=hold)},
    ) as e:
        spec = dict(
            schema=1,
            name="overlap",
            version=1,
            root=dict(op="map", count=n, body=dict(op="task", use="hold")),
        )
        r = await e.execute(spec, simulate=True, limit=limit)
        if (
            r["state"] != "completed"
            or r["result"]["value"] != list(range(n))
            or peak != limit
            or len(ids) != n
            or r["reserved"]
            or r["charged"]
        ):
            raise RuntimeError("Scale test failed")
        return dict(
            tasks=n,
            peak=peak,
            seconds=round(time.monotonic() - started, 3),
            charged=r["charged"],
        )


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("directory")
    p.add_argument("--count", type=int, default=4096)
    p.add_argument("--limit", type=int, default=2048)
    args = p.parse_args()
    print(json.dumps(asyncio.run(exercise(args.directory, args.count, args.limit))))
