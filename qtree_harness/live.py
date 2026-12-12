"""Optional, metered workers. Only an operator may attach an existing PCC parent."""

from dataclasses import replace

from qtree_flow import Action, Refused, Unconfirmed, webos
from qtree_flow.policies import canonical, digest

from .core import Harness
from .registry import keys


def message(task):
    x = task["inputs"]
    strategy = task["strategy"]
    if task["stage"] == "verify" and set(x) == {"a", "b"}:
        prompt = f"What is {x['a']} + {x['b']}? Reply with only the resulting integer."
        if strategy == "incorrect":
            prompt = f"Start again. Add the integers {x['b']} and {x['a']}. Output just the sum."
        tokens = 12
    else:
        prompt = "Return only one JSON value for this task. No Markdown.\n" + canonical(
            {k: task[k] for k in ("stage", "inputs", "prior", "instruction")}
        )
        tokens = 96
    if strategy == "format" or task["prompt"] == "precise":
        prompt += (
            " Output valid JSON, with no introduction, explanation or code fences."
        )
    if strategy == "conflict":
        prompt += " Independently check the answer before replying."
    return dict(prompt=prompt, max_tokens=tokens)


def adapter(q, pool, parents):
    base = webos.action(q, parents=parents)

    def execute(call, data):
        try:
            request = message(data)
            webos.payload(pool[call.worker.id], request)
        except (ValueError, TypeError, KeyError):
            raise Refused("Invalid prompt") from None
        return base.execute(replace(call, worker=pool[call.worker.id]), request)

    def recover(call, data):
        if not (call.checkpoint or {}).get("answer_hash"):
            # No durable answer. A recovery must never send again.
            raise Unconfirmed()
        return base.recover(call, message(data))

    return Action(
        execute,
        "answer",
        lambda w, d: 2400000,
        recover,
        bounded=True,
        version=digest(["webos-1", parents]),
        description="One capped WebOS request. CPU uses an existing PCC checkpoint.",
    )


def connect(directory, ids, *, parents=None, **kw):
    if (
        not isinstance(ids, list)
        or not ids
        or not all(isinstance(k, str) for k in ids)
        or len(set(ids)) != len(ids)
    ):
        raise ValueError("List approved groups explicitly")
    q = webos.launcher()
    parents = parents or {}
    pool = {w.id: w for w in webos.discover(q, include_readers=True) if w.id in ids}
    if set(pool) != set(ids) or set(parents) != {
        w.id for w in pool.values() if w.processor == "cpu"
    }:
        raise ValueError("Unknown, offline or unprepared worker")
    for p in parents.values():
        keys(p, ["thread", "turn", "quote", "prompt", "answer"])
    workers = [
        replace(
            w,
            capabilities=("answer",),
            checkpoints=("parent",) if w.id in parents else (),
        )
        for w in pool.values()
    ]
    return Harness(
        directory,
        workers=workers,
        action=adapter(q, pool, parents),
        backend="webos",
        settings=dict(ids=ids, parents=parents),
        **kw,
    )
