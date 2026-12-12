"""Opt-in WebOS text adapter. Only the locally installed Qcodex launcher reads the key."""

import importlib.util
import sys
from pathlib import Path
from uuid import UUID, uuid5

from .actions import Action, Output, Refused, Unconfirmed
from .policies import digest, integer
from .schedule import Worker


def launcher():
    path = (Path.home() / ".local/bin/qcodex").resolve(strict=True)
    if path.name != "qcodex.py":
        raise ValueError("Install the Qcodex Python launcher")
    spec = importlib.util.spec_from_file_location("_qtree_qcodex", path)
    q = importlib.util.module_from_spec(spec)
    sys.path.insert(0, str(path.parent))
    try:
        spec.loader.exec_module(q)
    finally:
        del sys.path[0]
    return q


def discover(q, *, include_readers=False):
    import fleet_config

    # WebOS availability grants no placement rights. The launcher applies
    # operator exclusions, then this home restricts the remaining hosts.
    registry = q.load_registry(q.discovery(q.get_key()))
    if not registry.get("discovered"):
        raise ValueError("Unavailable live registry")
    allowed = fleet_config.load().inference_hosts
    workers = []
    for r in registry["models"]:
        g = r["worker_group"]
        if (
            g["host"] not in allowed
            or g["processor"] != "gpu"
            and not (
                include_readers
                and g["processor"] == "cpu"
                and g.get("continuation_only")
            )
            or g["maintenance"]
            or not g.get("cc_per_1000")
            or not g["slots"]
        ):
            continue
        if r["id"] != "qwen4-" + g["host"] + "-" + g["processor"]:
            raise ValueError("Discovery identity mismatch")
        workers.append(
            Worker(
                r["id"],
                g["slots"],
                g["host"],
                g["processor"],
                r["id"],
                ("webos",),
                context=g["context_tokens"],
                price=g["cc_per_1000"],
            )
        )
    return workers


def payload(w, data):
    if not isinstance(data, dict) or data.keys() - {"prompt", "max_tokens"}:
        raise ValueError("Expected prompt and optional max_tokens")
    prompt = data.get("prompt")
    if (
        not isinstance(prompt, str)
        or not prompt.strip()
        or len(prompt.encode()) > 65536
    ):
        raise ValueError("Expected 1 to 65536 bytes of text")
    limit = integer(data.get("max_tokens", 128), positive=True)
    if limit > 32768:
        raise ValueError("Too many output tokens")
    return dict(
        model=w.model,
        messages=[dict(role="user", content=prompt)],
        temperature=0,
        max_tokens=limit,
        reasoning_effort="off",
        stream=False,
    )


def ceiling(w, data):
    payload(w, data)
    # A lower task max_cc is passed through to the WebOS authorization transaction.
    return 2400000


def action(q, *, parents=None):
    def result(call, data, reply):
        turn = UUID(call.id)
        thread = uuid5(turn, "thread")
        r = q.turn_usage(thread, turn, True)
        if (
            r["thread"] != str(thread)
            or r["turn"] != str(turn)
            or r["pending"]
            or r["requests"] != 1
            or r["workers"] != [call.worker.id]
        ):
            raise Unconfirmed()
        receipt = dict(r, id="turn-" + call.id)
        if r["completed"] != 1 or reply is None:
            return Output(
                receipt=receipt,
                success=False,
                event="budget"
                if (call.checkpoint or {}).get("code") == "insufficient_cc"
                else "failed",
                info={"error": "No confirmed answer"},
            )
        if digest(reply) != call.checkpoint["answer_hash"]:
            raise Unconfirmed()
        return Output(reply, receipt=receipt, info={"usage_receipt": receipt["id"]})

    def recover(call, data):
        return result(call, data, (call.checkpoint or {}).get("answer"))

    def execute(call, data):
        turn = UUID(call.id)
        thread = uuid5(turn, "thread")
        headers = {
            "X-WebOS-QCodex-Thread": str(thread),
            "X-WebOS-QCodex-Turn": call.id,
            "Idempotency-Key": "qtree-" + call.id,
        }
        pool = discover(q, include_readers=True) if parents else discover(q)
        if call.worker not in pool:
            raise Refused("Worker no longer approved or its price changed")
        post = payload(call.worker, data)
        if call.worker.processor == "cpu":
            parent = (parents or {}).get(call.worker.id)
            if not parent:
                raise Refused("CPU work requires a pinned, prepared parent")
            try:
                offer = q.chat_cache(
                    parent["thread"], "quote-cpu", target=call.worker.id
                )
            except RuntimeError:
                raise Refused("Parent unavailable") from None
            if (
                any(offer[k] != parent[k] for k in ("quote", "turn", "thread"))
                or offer["model"] != call.worker.id
            ):
                raise Refused("CPU parent changed")
            headers["X-WebOS-QCodex-Fork-Parent"] = parent["thread"]
            post["messages"][:0] = [
                dict(role="user", content=parent["prompt"]),
                dict(role="assistant", content=parent["answer"]),
            ]
        post["webos_max_cc"] = call.ceiling
        call.mark(thread=str(thread), turn=call.id, request=digest(post))
        status, out = q.http_json(
            q.BASE + "/chat/completions",
            q.get_key(),
            post,
            timeout=915,
            extra_headers=headers,
        )
        if status != 200:
            code = out.get("error", {})
            code = code.get("code") if isinstance(code, dict) else None
            call.mark(status=status, code=code)
            if status in (400, 401, 403) or code == "account_busy":
                raise Refused("WebOS declined " + str(status))
            return result(call, data, None)
        text = out["choices"][0]["message"]["content"].strip()
        call.mark(answer=text, answer_hash=digest(text))
        return result(call, data, text)

    return Action(
        execute,
        "webos",
        ceiling,
        recover,
        bounded=True,
        description="Independent greedy WebOS text request. One new thread per attempt.",
    )
