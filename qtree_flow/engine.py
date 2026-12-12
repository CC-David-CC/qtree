"""Execution at one project home. The owner can be replaced after any journal write."""

from __future__ import annotations

import asyncio
import contextlib
import json
import time

from .actions import Action, Call, Output, Refused, Unconfirmed, invoke
from .journal import TERMINAL, Busy, Corrupt, Journal
from .policies import canonical, digest, integer, validate
from .schedule import Scheduler, Worker
from .spec import EVENTS, document, resolve
from .steps import Halt, Steps, record


async def identity(call, data):
    return data


class Engine:
    def __init__(self, directory=None, *, workers=None, actions=None, validators=None):
        pool = list(workers) if workers is not None else [Worker("local")]
        self.workers = {w.id: w for w in pool}
        if len(pool) != len(self.workers):
            raise ValueError("Duplicate worker")
        self.actions = {
            "identity": Action(identity, repeatable=True),
            **(actions or {}),
        }
        self.validators = validators or {}
        self.j = Journal(directory)

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()

    def close(self):
        self.j.close()

    def plan(
        self,
        spec,
        params=None,
        *,
        workers=None,
        limit=None,
        simulate=False,
        context=None,
    ):
        uses, checks = document(spec)
        if uses - self.actions.keys() or checks - self.validators.keys():
            raise ValueError("Unregistered action or validator")
        pool = sorted(self.workers if workers is None else set(workers))
        if not set(pool) <= self.workers.keys():
            raise ValueError("Unknown worker")
        params = {**spec.get("params", {}), **(params or {})}
        eligible = {}
        for action in sorted(uses):
            eligible[action] = [
                k
                for k in pool
                if self.workers[k].handles(self.actions[action].capability, {})
            ]
        slots = sum(self.workers[i].slots for i in pool)
        limit = integer(
            limit if limit is not None else spec.get("limit", max(1, slots)),
            positive=True,
        )
        if limit > spec.get("limit", limit):
            raise ValueError("Limit exceeds workflow definition")
        scope = dict(
            workers=[self.workers[k].public() for k in pool],
            limit=limit,
            actions={a: self.actions[a].public() for a in sorted(uses)},
            validators={
                k: str(getattr(self.validators[k], "version", "1"))
                for k in sorted(checks)
            },
            eligible=eligible,
            simulate=bool(simulate),
            context=context,
        )
        from .estimate import costs

        scope["costs"] = costs(spec, params, scope)
        canonical([scope, params])
        return dict(spec=spec, inputs=params, scope=scope)

    def preview(self, spec, params=None, *, project=None, rid=None, parent=None, **kw):
        return self.j.create(
            **self.plan(spec, params, **kw), project=project, rid=rid, parent=parent
        )

    def control(self, rid, op, **kw):
        return self.j.control(rid, op, **kw)

    def approve(self, rid, proof):
        return self.control(rid, "approve", proof=proof)

    def inspect(self, rid, **kw):
        return self.j.inspect(rid, **kw)

    async def execute(self, spec, params=None, **kw):
        """Trusted Python convenience API. Calling execute approves the supplied plan."""
        r = self.preview(spec, params, **kw)
        self.approve(r["rid"], r["proof"])
        return await self.run(r["rid"])

    async def run(self, rid):
        row = self.j.run(rid)
        if row["state"] in TERMINAL:
            return row
        with self.j.claim(rid) as owner:
            r = self.j.run(rid)
            scope = r["scope"]
            try:
                current = self.plan(
                    r["spec"],
                    r["inputs"],
                    workers=[w["id"] for w in scope["workers"]],
                    limit=scope["limit"],
                    simulate=scope["simulate"],
                    context=scope["context"],
                )
                if "costs" not in scope:
                    current["scope"].pop("costs")
                if digest(current["scope"]) != digest(scope):
                    raise ValueError("Scope changed")
            except ValueError:
                self.j.state(
                    rid, owner, "paused", reason="Approved actions or resources changed"
                )
            else:
                await Runner(self, r, owner).drive()
        return self.j.run(rid)


class Runner(Steps):
    def __init__(self, engine, r, owner):
        self.e = engine
        self.j = engine.j
        self.scheduler = Scheduler(self.j)
        self.r = r
        self.spec = r["spec"]
        self.rid = r["rid"]
        self.owner = owner
        self.pool = {w["id"]: engine.workers[w["id"]] for w in r["scope"]["workers"]}
        self.sim = r["scope"]["simulate"]
        self.stop = None
        self.background = set()
        self.tails = set()
        self.tail_tasks = {}
        self.withdrawn = set()
        self.gates = {}
        self.updated = asyncio.Event()
        self.active = asyncio.Semaphore(r["scope"]["limit"])

    def control(self):
        row = self.j.db.execute(
            "SELECT requested,concurrency,charged,reserved,owner FROM runs WHERE rid=?",
            (self.rid,),
        ).fetchone()
        if row["owner"] != self.owner:
            raise Busy("Stale owner")
        if row["requested"] or self.stop:
            raise Halt(row["requested"] or self.stop)
        return row

    def withdrawn_path(self, path):
        return any(path == k or path.startswith(k + "/") for k in self.withdrawn)

    async def heartbeat(self):
        while True:
            await asyncio.sleep(5)
            self.j.heartbeat(self.rid, self.owner)

    async def drive(self):
        heartbeat = asyncio.create_task(self.heartbeat())
        result = None
        reason = None
        state = "failed"
        try:
            for attempt in self.j.unsettled(self.rid):
                self.j.adopt(attempt, self.owner)
                await self.dispatch(attempt, recovery=True)
            self.control()
            for path, sha in self.j.db.execute(
                "SELECT path,recipe FROM tails WHERE rid=?", (self.rid,)
            ).fetchall():
                self.resume_tail(path, self.j.read_artifact(sha))
            env = dict(
                params=self.r["inputs"],
                input=self.r["inputs"],
                prev=None,
                steps={},
                depth=0,
            )
            deadline = (
                self.r["started"] + self.spec["timeout"]
                if "timeout" in self.spec
                else None
            )
            result = await self.node(self.spec["root"], env, "root", {}, deadline)
            state = "completed" if result["accepted"] else "failed"
            if not result["accepted"]:
                reason = result["state"]
        except Halt as h:
            self.stop = str(h)
        except (
            ValueError,
            TypeError,
            KeyError,
            IndexError,
            OverflowError,
            ZeroDivisionError,
        ) as ex:
            self.stop = "definition: " + str(ex)[:240]
        finally:
            try:
                while self.background:
                    batch = set(self.background)
                    if asyncio.current_task().cancelling():
                        for task in batch:
                            task.cancel()
                    answers = await asyncio.gather(*batch, return_exceptions=True)
                    self.background -= batch
                    for ans in answers:
                        if isinstance(ans, Halt):
                            self.stop = str(ans)
                        elif isinstance(ans, BaseException):
                            raise ans
            finally:
                heartbeat.cancel()
                with contextlib.suppress(asyncio.CancelledError):
                    await heartbeat
        pending = self.j.unsettled(self.rid)
        requested = self.j.run(self.rid)["requested"]
        if pending:
            state, reason = "paused", "reconcile:" + pending[0]["id"]
        elif requested == "cancel" or self.stop == "cancel":
            state, reason = "cancelled", "cancelled"
        elif self.stop or requested:
            reason = self.stop or requested
            state = "failed" if reason.startswith("definition:") else "paused"
        self.j.state(self.rid, self.owner, state, result=result, reason=reason)

    def checked(self, rec, validation):
        rule = validation.get("rule")
        if rule is None or not rec["success"]:
            return rec
        try:
            ok, checks = validate(
                rule, rec["value"], rec["info"], validation["env"], self.e.validators
            )
        except Exception as ex:
            ok, checks = (
                False,
                [dict(rule="error", passed=False, error=type(ex).__name__)],
            )
        rec["checks"] = checks
        rec["valid"] = ok
        rec["accepted"] &= ok
        if not ok:
            rec["state"] = (
                "confidence"
                if any(x["rule"] == "confidence" and not x["passed"] for x in checks)
                else "invalid"
            )
        return rec

    def validation(self, node, env):
        rule = node.get("validate")
        if rule is None:
            return {}
        # Avoid materializing the entire parent array for every mapped element.
        context = {}

        def fields(x):
            if isinstance(x, dict):
                if "custom" in x:
                    context.update(env)
                elif x.keys() == {"$"}:
                    key = x["$"].split(".")[0]
                    if key in env:
                        context[key] = env[key]
                else:
                    for v in x.values():
                        fields(v)
            elif isinstance(x, list):
                for v in x:
                    fields(v)

        fields(rule)
        return dict(rule=rule, env=context)

    async def dispatch(self, a, *, recovery=False):
        action = self.e.actions[a["action"]]
        worker = self.pool[a["worker"]]
        loop = asyncio.get_running_loop()

        def save(data):
            def persist():
                self.j.bookmark(a["id"], self.owner, data)

            try:
                here = asyncio.get_running_loop()
            except RuntimeError:
                here = None
            if here is loop:
                persist()
            else:

                async def sync():
                    persist()

                asyncio.run_coroutine_threadsafe(sync(), loop).result()

        call = Call(
            a["id"],
            self.rid,
            a["path"],
            a["ordinal"],
            worker,
            a["ceiling"],
            a["deadline"],
            json.loads(a["checkpoint"]) if a["checkpoint"] else None,
            save,
        )
        inputs = self.j.read_artifact(a["input_hash"])
        pure = action.repeatable and not a["ceiling"] and not action.external_billing
        try:
            fn = action.execute
            if self.sim:
                fn = action.simulated or identity
            elif recovery:
                if action.recover:
                    fn = action.recover
                elif not pure:
                    raise Unconfirmed("Recovery requires a receipt")
            output = await invoke(fn, call, inputs)
            if not isinstance(output, Output):
                output = Output(output)
            if self.sim:
                output.receipt.setdefault("cc", a["ceiling"])
                output.receipt.setdefault("id", "simulated-" + call.id)
            if (a["ceiling"] or action.external_billing) and not {
                "id",
                "cc",
            } <= output.receipt.keys():
                raise Unconfirmed("Missing receipt")
            if output.event and output.event not in EVENTS:
                raise ValueError("Unknown event")
            canonical([output.value, output.info, output.receipt])
            integer(output.receipt.get("cc", 0))
        except Refused as ex:
            output = Output(
                success=False, event="unavailable", info=dict(error=str(ex)[:200])
            )
        except Exception as ex:
            if not (pure or self.sim) or isinstance(ex, Unconfirmed):
                self.j.uncertain(a, self.owner, type(ex).__name__)
                self.stop = "reconcile:" + a["id"]
                raise Halt(self.stop) from None
            output = Output(success=False, info=dict(error=type(ex).__name__))
        state = output.event or ("success" if output.success else "failed")
        rec = record(
            output.value,
            state,
            info=output.info,
            receipt=output.receipt,
            worker=worker.id,
            attempt=a["id"],
            score=output.info.get("score", 0),
        )
        if not output.success:
            rec.update(success=False, accepted=False, valid=False)
        if a["deadline"] is not None and time.time() > a["deadline"]:
            rec.update(state="timeout", accepted=False, valid=False, success=False)
        self.checked(rec, json.loads(a["validation"]))
        self.j.settle(a, self.owner, rec)
        self.updated.set()
        return rec

    def candidates(self, node, data):
        action = self.e.actions[node["use"]]
        filters = node.get("resources", {})

        def quote(w):
            ceiling = action.cost(w, data)
            if action.bounded and node.get("max_cc"):
                return min(node["max_cc"], ceiling)
            return ceiling

        return [
            (w, quote(w))
            for w in self.pool.values()
            if w.handles(action.capability, filters)
        ]

    async def task(self, node, env, path, limits, deadline):
        if self.e.actions[node["use"]].external_billing and (
            self.r["budget"] is not None
            or "task_cc" in node
            or "max_cc" in node
            or any(v is not None for v in limits.values())
        ):
            return record(
                None,
                "budget",
                info={"error": "This adapter uses an external rate-only approval"},
            )
        data = resolve(node.get("input", {"$": "input"}), env)
        candidates = self.candidates(node, data)
        if not candidates:
            return record(None, "unavailable")
        mode = node.get("select", "one")
        if mode in ("all", "many", "eligible") or node.get("count", 1) > 1:
            selected = self.j.decision(self.rid, path, "selection")
            if selected is None:
                count = node.get("count", len(candidates))
                ranked = self.scheduler.rank(
                    candidates,
                    node["use"],
                    node.get("resources", {}),
                    [self.rid, path],
                    mode == "weighted",
                )
                if mode == "eligible":
                    ranked = [x for x in ranked if x[0][0]]
                if node.get("resources", {}).get("distinct"):
                    seen = set()
                    ranked = [
                        x
                        for x in ranked
                        if x[1].host not in seen and not seen.add(x[1].host)
                    ]
                    if "count" not in node:
                        count = len(ranked)
                if not ranked or "count" in node and len(ranked) < count:
                    return record(None, "unavailable")
                selected = self.j.decision(
                    self.rid,
                    path,
                    "selection",
                    dict(workers=[x[1].id for x in ranked[:count]]),
                )
            steps = []
            for i, w in enumerate(selected["workers"]):
                item = {
                    k: v
                    for k, v in node.items()
                    if k
                    not in (
                        "count",
                        "select",
                        "limit",
                        "outstanding",
                        "collect",
                        "accept",
                        "needs",
                        "when",
                        "budget_cc",
                    )
                }
                item.update(
                    resources={**node.get("resources", {}), "workers": [w]},
                    id="w" + str(i),
                    weight=node.get("weight", self.pool[w].weight),
                )
                steps.append(item)
            return await self.fan(
                {**node, "op": "parallel", "steps": steps}, env, path, limits, deadline
            )
        if "task_cc" in node:
            limits[path] = min(
                node["task_cc"],
                limits[path] if limits[path] is not None else node["task_cc"],
            )
        previous = self.j.attempts(self.rid, path)
        cutoff = self.j.node(self.rid, path)["start"] + node.get("wait_for_slot", 300)
        validation = self.validation(node, env)
        while True:
            if self.withdrawn_path(path):
                return record(None, "cancelled")
            if previous:
                last = previous[-1]
                if last["result"] is None:
                    raise Halt("reconcile:" + last["id"])
                rec = json.loads(last["result"])
                row = self.j.db.execute(
                    "SELECT digest FROM receipts WHERE attempt=?", (last["id"],)
                ).fetchone()
                if not row or digest(rec) != row[0]:
                    raise Corrupt("Attempt record changed")
                if rec["accepted"] or len(previous) > node.get("retry", 0):
                    return rec
                await self.delay(last["finish"] + node.get("backoff", 0), deadline)
                if node.get("reassign", True) is False:
                    candidates = [x for x in candidates if x[0].id == last["worker"]]
            async with self.active:
                while True:
                    self.control()
                    if self.withdrawn_path(path):
                        return record(None, "cancelled")
                    if deadline and time.time() >= deadline:
                        return record(None, "timeout")
                    gates = [self.gates[key] for key in limits if key in self.gates]
                    if any(g.locked() for g in gates):
                        status = "capacity"
                    else:
                        status, a = self.scheduler.reserve(
                            self.r,
                            self.owner,
                            path,
                            node,
                            data,
                            candidates,
                            limits,
                            deadline,
                            [p["worker"] for p in previous],
                            validation,
                        )
                    if status == "active":
                        break
                    if status == "budget":
                        return record(None, "budget")
                    if status == "unavailable" and time.time() >= cutoff:
                        return record(None, "unavailable")
                    self.updated.clear()
                    with contextlib.suppress(TimeoutError):
                        await asyncio.wait_for(self.updated.wait(), 0.1)
                for gate in gates:
                    await gate.acquire()
                try:
                    rec = await self.dispatch(a)
                finally:
                    for gate in gates:
                        gate.release()
            if rec["accepted"] or len(previous) >= node.get("retry", 0):
                return rec
            previous = self.j.attempts(self.rid, path)
