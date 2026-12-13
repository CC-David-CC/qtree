"""Fixed control flow, one budget, and immutable, data-only build plans."""

from __future__ import annotations

import copy
import re

from qtree_flow import Action
from qtree_flow.policies import canonical
from qtree_harness.core import match, ref
from qtree_harness.registry import keys

from . import assembly, packets
from . import planning as plan


def compile_flow(ctx):
    from .flow import branch, sequence, task

    if ctx["auto"] not in plan.REPLAYABLE:
        raise ValueError("Unknown planner version")
    workers = ctx["workers"]

    def generate(worker):
        return dict(
            op="task",
            use="generate",
            resources=dict(workers=[worker]),
            max_cc=ctx["per_request"],
            input=dict(prompt=ref("prev.prompt"), max_tokens=1536),
            wait_for_slot=900,
        )

    search = ref("steps.discovery.value")

    def investigator(role):
        # A proposal is terminal. Requests for more context do not authorize retries.
        return dict(
            op="loop",
            max=3,
            input=dict(reads=[]),
            until=match("prev.done", True),
            body=sequence(
                dict(
                    task("ask", search=search, role=role, turn=ref("prev")), id="prompt"
                ),
                generate(workers[role % len(workers)]),
                task(
                    "interpret",
                    role=role,
                    search=search,
                    reply=ref("prev"),
                    reads=ref("steps.prompt.value.reads"),
                ),
            ),
        )

    if ctx["strategy"] == "direct":
        proposals = task("direct", search=search)
    elif ctx["strategy"] == "independent":
        proposals = dict(
            op="parallel",
            steps=[investigator(0), investigator(1)],
            accept="all",
            collect="values",
            outstanding="drain",
        )
    else:
        proposals = sequence(
            dict(investigator(0), id="first"),
            branch(
                match("prev.valid", True),
                dict(op="value", value=[ref("prev")]),
                sequence(
                    investigator(1),
                    dict(op="value", value=[ref("steps.first.value"), ref("prev")]),
                ),
            ),
        )
    decision = ref("steps.selection.value")
    steps = [
        dict(task("baseline"), id="original"),
        dict(task("discover"), id="discovery"),
        proposals,
        dict(task("decide", replies=ref("prev")), id="selection"),
        branch(
            match("prev.conflict", True),
            dict(
                op="wait",
                signal="planChoice",
            ),
            dict(op="value", value=True),
        ),
        task("select_plan", decision=decision, first=ref("prev")),
    ]
    if ctx["drafts"]:
        steps.append(
            dict(
                op="approve",
                name="examplesApproval",
                message="Confirm the proposed expected results before writing.",
            )
        )
    steps.append(dict(task("seal", plan=ref("prev")), id="plan"))
    frozen = ref("steps.plan.value")

    def attempt(retry):
        return sequence(
            task(
                "packet",
                plan=frozen,
                item=ref("item"),
                prior=ref("prev") if retry else None,
            ),
            dict(
                op="switch",
                on=ref("item.retry" if retry else "item.worker"),
                cases={w: generate(w) for w in workers},
            ),
            task("evaluate", plan=frozen, item=ref("item"), reply=ref("prev")),
        )

    wave = sequence(
        dict(task("ready", plan=frozen, accepted=ref("prev")), id="batch"),
        dict(
            op="map",
            items=ref("prev.items"),
            accept="all",
            collect="values",
            outstanding="drain",
            body=dict(
                op="fallback",
                body=attempt(False),
                otherwise=attempt(True),
                on=["failed", "unavailable", "invalid"],
            ),
        ),
        task(
            "collect", plan=frozen, batch=ref("steps.batch.value"), results=ref("prev")
        ),
    )
    steps.extend(
        [
            dict(
                op="loop",
                max=plan.LIMIT,
                body=wave,
                input=dict(accepted=[]),
                until=match("prev.done", True),
            ),
            task(
                "prepare",
                plan=frozen,
                evidence=ref("prev.accepted"),
                baseline=ref("steps.original.value"),
            ),
            task("deliver", plan=frozen, manifest=ref("prev")),
        ]
    )
    return dict(
        schema=1,
        name="automatic-build",
        version=1 if ctx["auto"] == "planning-1" else 2,
        budget_cc=ctx["max_cc"],
        limit=ctx["limit"],
        root=sequence(*steps),
    )


class Automatic(assembly.Build):
    def discover(self, call, data):
        assembly.current(self.ctx)
        return plan.discover(self.ctx, self.files)

    def direct(self, call, data):
        return [dict(plan=plan.direct(self.ctx, data["search"], self.repos))]

    def ask(self, call, data):
        assembly.current(self.ctx)
        reads = data["turn"]["reads"]
        return dict(
            reads=reads,
            prompt=plan.prompt(self.ctx, data["search"], data["role"], reads),
        )

    def interpret(self, call, data):
        try:
            text = data["reply"]
            if isinstance(text, str):
                block = re.fullmatch(
                    r"\x60{3}(?:json)?\s*(.*?)\s*\x60{3}", text.strip(), re.S
                )
                if block:
                    text = block[1]
            raw = packets.parse(text)
            if isinstance(raw, dict) and "read" in raw:
                keys(raw, ["read"])
                if len(data["reads"]) >= 2:
                    raise ValueError("Read allowance exhausted")
                batch = plan.followup(data["search"], self.files, raw["read"])
                return dict(done=False, reads=data["reads"] + [batch])
            proposed = plan.proposal(self.ctx, data["search"], raw, self.repos)
            return dict(done=True, role=data["role"], valid=True, plan=proposed)
        except (
            ValueError,
            TypeError,
            OverflowError,
            RecursionError,
            AttributeError,
            KeyError,
        ) as exc:
            return dict(
                done=True,
                role=data["role"],
                valid=False,
                reason=str(exc)[:180]
                if type(exc) is ValueError
                else "Invalid proposal",
            )

    def decide(self, call, data):
        return plan.decide(self.ctx, data["replies"])

    def select_plan(self, call, data):
        decision = data["decision"]
        return decision["options"][0 if data["first"] else 1]

    def seal(self, call, data):
        assembly.current(self.ctx)
        self.bind(data["plan"])
        return data["plan"]

    def bind(self, frozen):
        # Each invocation has a private view. No mutation of approved context or shared worker state.
        build = copy.copy(self)
        build.ctx = plan.effective(self.ctx, frozen)
        build.parts = build.ctx["requirements"]
        build.tests = plan.contract(self.rule, frozen["examples"])["tests"]
        return build

    def ready(self, call, data):
        assembly.current(self.ctx)
        parts = data["plan"]["parts"]
        deps = assembly.dependencies(parts)
        pool = self.ctx["workers"]
        completed = {x["part"]: x for x in data["accepted"]["accepted"]}
        items = []
        for i, p in enumerate(parts):
            k = p["id"]
            if k not in completed and all(d in completed for d in deps[k]):
                items.append(
                    dict(
                        part=i,
                        parents=[completed[x] for x in deps[k]],
                        worker=pool[i % len(pool)],
                        retry=pool[(i + 1) % len(pool)],
                    )
                )
        if not items:
            return assembly.fail("No eligible work remains")
        return dict(items=items, accepted=list(completed.values()))

    def packet(self, call, data):
        build = self.bind(data["plan"])
        i = data["item"]["part"]
        part = build.parts[i].copy()
        build.parts = list(build.parts)
        build.parts[i] = part
        # A planner nominates locations. Its commentary cannot supersede the contract.
        src = build.files[part["repo"]].get(part["path"], "")
        if src and part["path"].endswith((".md", ".txt")):
            part["goal"] += (
                "\nKeep existing signatures and examples verbatim. "
                "Add a separate section for the new behavior."
            )
        if len(src.encode()) > 6000:
            n = part["anchor"]
            part["window"] = [max(1, n - 45), n + 60]
        for o in self.ctx["outcomes"]:
            if o["id"] in part["covers"] and o.get("target"):
                part["goal"] += (
                    "\nConfirmed examples for "
                    + o["target"]
                    + ": "
                    + canonical(o.get("examples") or data["plan"]["examples"][o["id"]])[
                        :1500
                    ]
                )
        return assembly.Build.packet(
            build, call, dict(**data["item"], prior=data["prior"])
        )

    def evaluate(self, call, data):
        return assembly.Build.evaluate(
            self.bind(data["plan"]), call, dict(**data["item"], reply=data["reply"])
        )

    def collect(self, call, data):
        ids = [data["plan"]["parts"][i["part"]]["id"] for i in data["batch"]["items"]]
        if [r["part"] for r in data["results"]] != ids:
            return assembly.fail("Assignment evidence mismatch")
        accepted = data["batch"]["accepted"] + data["results"]
        return dict(accepted=accepted, done=len(accepted) == len(data["plan"]["parts"]))

    def prepare(self, call, data):
        return assembly.Build.prepare(self.bind(data["plan"]), call, data)

    def deliver(self, call, data):
        return assembly.Build.deliver(self.bind(data["plan"]), call, data)

    def actions(self):
        actions = super().actions()
        for action in actions.values():
            action.version = plan.VERSION
        for n in (
            "discover",
            "ask",
            "direct",
            "interpret",
            "decide",
            "select_plan",
            "seal",
            "ready",
            "collect",
        ):
            actions[n] = Action(
                getattr(self, n), "code", repeatable=True, version=plan.VERSION
            )
        return actions


def replay(ctx, trace, j):
    def values(key):
        return [
            a["result"]["value"]
            for a in trace["attempts"]
            if a["action"] == key and a["result"] and a["result"]["success"]
        ]

    decisions = values("decide")
    proposals = values("direct")
    if decisions:
        replies = (
            proposals[0]
            if proposals
            else sorted(
                (x for x in values("interpret") if x.get("done")),
                key=lambda x: x["role"],
            )
        )
        # Concurrent planning attempts may finish in a different order.
        regenerated = plan.decide(ctx, replies)
        if regenerated != decisions[0]:
            raise ValueError("Plan evidence mismatch")
    sealed = values("seal")
    if sealed:
        choice = True
        if decisions[0]["conflict"]:
            signal = j.signal(trace["rid"], "planChoice")
            if not signal or signal[0] not in ("true", "false"):
                raise ValueError("Missing plan selection")
            choice = signal[0] == "true"
        if ctx["drafts"]:
            approved = j.signal(trace["rid"], "examplesApproval")
            if not approved or approved[0] != "true":
                raise ValueError("Unconfirmed examples")
        if sealed != [decisions[0]["options"][0 if choice else 1]] or sealed != values(
            "select_plan"
        ):
            raise ValueError("Unapproved plan")
        assembly.replay(plan.effective(ctx, sealed[0]), trace)
    elif trace["state"] == "completed" or values("evaluate") or values("deliver"):
        raise ValueError("Missing sealed plan")
