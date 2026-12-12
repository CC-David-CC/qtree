"""Trusted registrations for application owners. Never pick an executable from a workflow."""

import json
from dataclasses import replace
from pathlib import Path

from .actions import Action, Output, Refused, Unconfirmed, invoke
from .policies import digest


def codex_readonly():
    """Explicit opt-in to a locally authenticated, ephemeral OpenAI Codex process."""
    import team_engine

    async def ask(c, input):
        if not isinstance(input, str) or not input.strip():
            raise Refused("Expected a brief")
        prompt = team_engine.safe_text(input)
        c.mark(provider="openai", request=digest(prompt))
        result = await team_engine.openai(prompt)
        return Output(
            result, receipt=dict(id=c.id, cc=0, provider="openai", external_usage=True)
        )

    return Action(
        ask,
        "openai",
        external_billing=True,
        description="External OpenAI account. No WebOS charges or automatic replay.",
    )


def qcodex_thread(folder, *, socket=None):
    """Fresh read-only thread per task. Restore interrupted turns by their exact app-server IDs."""
    import fleet
    import team_engine
    from workspace import messages

    folder = Path(folder).resolve(strict=True)

    def connect():
        return fleet.session(
            folder, [fleet.QCODEX, "--thinking", "off", "--timeout", "930"], socket
        )

    async def recover(call, input):
        ids = call.checkpoint or {}
        if not ids.get("turn"):
            raise Unconfirmed("No turn acknowledgment")
        receipt = await fleet.receipt(ids["thread"], ids["turn"])
        if receipt["workers"] != [call.worker.model] or receipt["pending"]:
            raise Unconfirmed()
        async with connect() as client:
            thread = await fleet.read_thread(client, ids["thread"])
        turn = next(x for x in thread["turns"] if x["id"] == ids["turn"])
        answer = messages(turn)[1] if turn["status"] == "completed" else None
        return Output(
            answer, dict(receipt, id="turn-" + ids["turn"]), success=bool(answer)
        )

    async def execute(call, input):
        prompt = team_engine.safe_text(input)
        async with connect() as client:
            thread = await fleet.branch(client, folder, call.worker.model)
            call.mark(thread=thread)
            await fleet.run(client, thread, prompt, lambda t: call.mark(turn=t))
        return await recover(call, input)

    return Action(
        execute,
        "qcodex",
        recover=recover,
        external_billing=True,
        version=digest([str(folder), str(socket)]),
        description="Read-only Qcodex app-server turn with WebOS metering",
    )


def model_review(adapter):
    """Wrap a trusted adapter that returns JSON. Agreement never asserts source evidence."""

    def wrap(fn):
        if not fn:
            return None

        async def evaluate(c, data):
            out = await invoke(fn, c, data)
            if not isinstance(out, Output):
                out = Output(out)
            try:
                verdict = json.loads(out.value)
                approved = (
                    isinstance(verdict, dict)
                    and verdict.get("accept") is True
                    and isinstance(verdict.get("reason"), str)
                    and bool(verdict["reason"].strip())
                )
            except (ValueError, TypeError):
                approved = False
            out.info = {**out.info, "model": approved}
            return out

        return evaluate

    return replace(
        adapter,
        execute=wrap(adapter.execute),
        recover=wrap(adapter.recover),
        version="review-1-" + adapter.version,
        description="Model judgment. " + adapter.description,
    )
