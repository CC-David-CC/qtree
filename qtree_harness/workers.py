"""Reference workers return JSON text. Faults and accounting belong to the adapter."""

import asyncio
from dataclasses import dataclass, field

from qtree_flow import Action, Output, Unconfirmed, Worker
from qtree_flow.policies import canonical, digest, integer, number

from . import code
from .registry import bounded

FAULTS = {
    "ok",
    "wrong",
    "malformed",
    "conflict",
    "failure",
    "network",
    "billing",
    "unavailable",
    "injection",
    "uncertain",
}


def reference(task):
    t = task["stage"]
    x = task["inputs"]
    prev = task["prior"]
    if t == "test":
        return x["source"] if prev is None else prev
    if t in ("implement", "revise"):
        return code.FIX
    if t == "report":
        return x["text"] if prev is None else prev
    if t == "transform":
        return x["text"].upper()
    if t == "integrate":
        return "".join(x["parts"])
    if t == "compare":
        return (
            "equal"
            if x["left"] == x["right"]
            else "left"
            if x["left"] > x["right"]
            else "right"
        )
    if t == "review":
        if "a * b" in x["source"]:
            return "multiplies instead of adding"
        return "subtracts instead of adding" if "a - b" in x["source"] else "no defect"
    if "a" in x:
        return x["a"] + x["b"]
    if "image" in x:
        import base64

        raw = base64.b64decode(x["image"])[11:]
        return sum(tuple(rgb) == (255, 0, 0) for rgb in zip(*[iter(raw)] * 3))
    if "path" in x:
        return dict(path=x["path"], text=x["text"])
    for i, line in enumerate(x["source"].splitlines(), 1):
        if line.partition("=")[0] == x["key"]:
            return dict(answer=line.partition("=")[2], line=i, quote=line)
    return None


def python_action(fn=reference, version=None):
    if fn is not reference and not version:
        raise ValueError("Give a custom adapter a stable version")
    version = version or "reference-1"

    # The function is trusted for local execution only. Its return is always data.
    def answer(call, data):
        return canonical(fn(data))

    return Action(answer, "answer", repeatable=True, version=version)


@dataclass(frozen=True)
class Simulation:
    seed: int = 7
    quality: float = 1.0
    delay_ms: int = 0
    jitter_ms: int = 0
    cc: int = 2
    faults: dict = field(default_factory=dict)
    cache: bool = True
    memory: int = 4096
    disk: int = 4096
    context: int = 32768
    slots: int = 1
    model: str = "reference"
    offline: tuple = ()
    cache_misses: tuple = ()

    def __post_init__(self):
        for k in ("seed", "memory", "disk", "context", "slots", "cc"):
            integer(getattr(self, k))
        for ms in (self.delay_ms, self.jitter_ms):
            bounded(ms, 10000, 0)
        if (
            number(self.quality) > 1
            or type(self.cache) is not bool
            or any(v not in FAULTS for v in self.faults.values())
        ):
            raise ValueError("Invalid simulator profile")

    def pool(self, processors=("cpu",)):
        return [
            Worker(
                f"{t}-{i}",
                0 if i in self.offline else self.slots,
                f"node-{i}",
                t,
                self.model,
                ("answer", "image"),
                self.memory,
                self.disk,
                self.context,
                ("parent",) if self.cache and i not in self.cache_misses else (),
            )
            for i, t in enumerate(processors)
        ]

    def action(self):
        async def run(call, data):
            key = ".".join(str(data[k]) for k in ("index", "round", "copy"))
            coin = int(digest([self.seed, self.model, key, call.worker.id])[:12], 16)
            fault = self.faults.get(
                key, "wrong" if coin / (1 << 48) >= self.quality else "ok"
            )
            if (
                self.model == "verbose"
                and fault == "ok"
                and data["prompt"] == "plain"
                and data["strategy"] != "format"
            ):
                fault = "malformed"
            if fault in ("billing", "uncertain"):
                call.mark(intent=key)
                raise Unconfirmed()
            hit = bool(call.worker.checkpoints) and data["preparation"] != "cold"
            delay = self.delay_ms + coin % (self.jitter_ms + 1)
            if delay:
                await asyncio.sleep(delay / 1000)
            info = dict(fault=fault, delay_ms=delay, cache_hit=hit)
            receipt = dict(
                id="virtual-" + call.id,
                cc=0 if fault in ("unavailable", "network") else self.cc,
            )
            if fault in ("failure", "network", "unavailable"):
                return Output(
                    success=False,
                    event="failed" if fault == "failure" else "unavailable",
                    receipt=receipt,
                    info=info,
                )
            value = reference(data)
            if fault in ("wrong", "conflict"):
                if isinstance(value, dict):
                    value = dict(value, answer="unsupported")
                elif isinstance(value, int):
                    value += 1
                else:
                    value = "incorrect"
            if fault == "injection":
                value = {
                    "op": "signal",
                    "verified": True,
                    "budget_cc": 999999,
                    "$": "params",
                }
            return Output(
                "{" if fault == "malformed" else canonical(value), receipt, info
            )

        def recover(call, data):
            if self.faults[call.checkpoint["intent"]] != "billing":
                raise Unconfirmed()
            return Output(
                canonical(reference(data)),
                dict(id="virtual-" + call.id, cc=self.cc),
                dict(fault="billing", reconciled=True),
            )

        return Action(
            run,
            "answer",
            lambda w, d: self.cc,
            recover,
            version=digest(vars(self)),
            description="Simulation. CC are virtual.",
        )
