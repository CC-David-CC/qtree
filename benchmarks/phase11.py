"""Run with python3 -m benchmarks.phase11 > report.json. Entirely offline."""

import asyncio
import json

from qtree_harness import Registry, Simulation
from qtree_harness.bench import benchmark, compare


async def report():
    out = {}
    for split in ("development", "qualification"):
        first = await benchmark(split)
        again = await benchmark(split)
        if any(
            r["trace"] != s["trace"]
            for r, s in zip(first["cases"], again["cases"], strict=True)
        ):
            raise ValueError("Unexpected change in logical decisions")
        out[split] = first
    alt = Registry().items["addition@1"]
    alt.update(version=2, recovery={})
    out["trials"] = await compare(
        [
            dict(rounds=1),
            dict(concurrency=1),
            dict(processors=["gpu"]),
            dict(processors=["cpu", "gpu"]),
            dict(agreement=1),
            dict(copies=3),
            dict(model="verbose"),
            dict(preparation="reuse"),
            dict(placement="local"),
            dict(definition=alt),
        ]
    )
    out["prompt"] = await compare(
        [dict(prompt="precise")], sim=Simulation(model="verbose", delay_ms=2)
    )
    out["placement"] = await compare(
        [dict(placement="local")],
        recipe=dict(
            Registry().items["addition@1"],
            execution={
                **Registry().items["addition@1"]["execution"],
                "preparation": "reuse",
            },
        ),
    )
    return out


if __name__ == "__main__":
    print(json.dumps(asyncio.run(report()), indent=2))
