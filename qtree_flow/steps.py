"""Pure control flow around journaled tasks. Logical paths are stable across replay."""

from __future__ import annotations

import asyncio
import json
import time
from dataclasses import asdict

from .policies import decide
from .spec import FANS, JOINS, MAX_DEPTH, MAX_TASKS, SERIAL, predicate, resolve


class Halt(Exception):
    pass


def record(value=None, state="success", **kw):
    ok = state in ("success", "signalled", "fallback", "skipped")
    return dict(
        dict(
            value=value,
            state=state,
            success=ok,
            valid=ok,
            accepted=ok,
            info={},
            checks=[],
            score=0,
        ),
        **kw,
    )


def propagate(rec):
    return {
        k: v
        for k, v in rec.items()
        if k not in ("seq", "id", "role", "weight", "output_hash", "cc")
    }


def collect(records, kind):
    if kind == "records":
        return records
    values = [r["value"] for r in records]
    if kind == "values":
        return values
    if kind == "count":
        return len(values)
    if kind in ("winner", "first", "last"):
        return values[-1 if kind == "last" else 0] if values else None
    if kind == "sum":
        return sum(values)
    if kind == "mean":
        return sum(values) / len(values)
    if kind == "min":
        return min(values)
    if kind == "max":
        return max(values)
    if kind == "unique":
        from .policies import canonical

        return list({canonical(v): v for v in values}.values())
    if kind == "concat":
        if all(isinstance(v, str) for v in values):
            return "".join(values)
        return [x for value in values for x in value]
    if kind == "merge":
        from .policies import canonical

        result = {}
        for value in values:
            if not isinstance(value, dict):
                raise ValueError("Merge requires object values")
            for k, v in value.items():
                if k in result and canonical(result[k]) != canonical(v):
                    raise Conflict("Conflicting values")
                result[k] = v
        return result
    raise ValueError("Unknown collector")


class Conflict(ValueError):
    pass


def verdict(decision, records, kind):
    if not decision["accepted"]:
        failures = [r["state"] for r in records if r and not r["accepted"]]
        reason = (
            "conflict"
            if decision["conflict"]
            else ("partial" if decision["valid"] else (failures or ["failed"])[0])
        )
        return record(
            None, reason, decision=decision, accepted=False, valid=False, success=False
        )
    selected = [records[i] for i in decision["indices"]]
    try:
        value = collect(selected, kind)
    except Conflict:
        return record(None, "conflict", decision=decision)
    return record(value, decision=decision, valid=all(r["valid"] for r in selected))


def from_values(values):
    if not isinstance(values, list):
        raise ValueError("Join requires an array or a preceding fan-out")
    return [dict(record(v), seq=i, cc=0) for i, v in enumerate(values)]


class Steps:
    async def delay(self, until, deadline):
        while (left := min(until, deadline or until) - time.time()) > 0:
            self.control()
            await asyncio.sleep(min(left, 0.15))

    async def node(self, n, env, path, limits, deadline):
        self.control()
        op = n["op"]
        inputs = {
            k: env[k] for k in ("item", "index", "iteration", "depth") if k in env
        }
        row = self.j.enter(
            self.rid, path, op, inputs, self.spec.get("max_tasks", MAX_TASKS)
        )
        if row["record"]:
            return self.j.result(row)
        if "timeout" in n:
            ends = row["start"] + n["timeout"]
            deadline = min(deadline or ends, ends)
        limits = {**limits, path: n.get("budget_cc")}
        if "limit" in n:
            self.gates.setdefault(path, asyncio.Semaphore(n["limit"]))
        if self.withdrawn_path(path):
            rec = record(None, "cancelled")
        elif "when" in n and not predicate(n["when"], env):
            rec = record(None, "skipped")
        elif (
            deadline and time.time() >= deadline and not self.j.attempts(self.rid, path)
        ):
            rec = record(None, "timeout")
        else:
            rec = await self.step(n, env, path, limits, deadline, row["start"])
            if op != "task" and rec["state"] != "skipped":
                self.checked(rec, self.validation(n, env))
        rec["id"] = n.get("id", path.rsplit("/", 1)[-1])
        rec["role"] = n.get("role", rec.get("role"))
        rec["weight"] = n.get("weight", 1)
        return self.j.finish_node(self.rid, path, rec)

    async def step(self, n, env, path, limits, deadline, start):
        op = n["op"]

        def child(node, key, **extra):
            return self.node(
                node, {**env, **extra}, path + "/" + str(key), limits, deadline
            )

        def val(key="value", default=None):
            return resolve(n[key], env) if key in n else default

        if op == "task":
            return await self.task(n, env, path, limits, deadline)
        if op == "value":
            return record(val())
        if op in FANS or op in ("parallel", "race", "graph"):
            return await self.fan(n, env, path, limits, deadline)
        if op in SERIAL:
            steps = {}
            last = env.get("last")
            prev = env.get("prev")
            for i, s in enumerate(n["steps"]):
                key = s.get("id", str(i))
                last = await child(
                    s,
                    key,
                    steps={**env.get("steps", {}), **steps},
                    prev=prev,
                    last=last,
                )
                steps[key] = last
                prev = last["value"]
                if not last["accepted"] or last.get("terminate"):
                    break
            return propagate(last)
        if op in JOINS:
            if "from" in n:
                records = from_values(val("from"))
            else:
                last = env.get("last") or {}
                if "group" in last:
                    records = self.j.read_artifact(last["group"])
                    group = last.get("group_path")
                    if group and group in self.tail_tasks:
                        await self.tail_tasks[group]
                    for index, item in enumerate(records):
                        if item is not None:
                            continue
                        key = last.get("members", {}).get(str(index), str(index))
                        child = (
                            self.j.node(self.rid, group + "/" + key) if group else None
                        )
                        records[index] = (
                            self.j.result(child)
                            if child and child["record"]
                            else record(None, "cancelled", id=key, seq=index, cc=0)
                        )
                else:
                    records = from_values(env["prev"])
            policy = n.get("accept", "gather" if op == "gather" else "all")
            decision = asdict(
                decide(policy, records, weights=[r.get("weight", 1) for r in records])
            )
            decision = self.j.decision(self.rid, path, "accept", decision)
            rec = verdict(
                decision,
                records,
                n.get(
                    "collect",
                    {
                        "merge": "merge",
                        "gather": "records",
                        "reduce": "values" if "using" in n else "sum",
                    }.get(op, "values"),
                ),
            )
            if rec["accepted"] and "using" in n:
                value = rec["value"]
                if op == "reduce":
                    accum = val("input")
                    for i, idx in enumerate(decision["indices"]):
                        outcome = await child(
                            n["using"],
                            i,
                            prev=accum,
                            item=records[idx]["value"],
                            index=i,
                        )
                        if not outcome["accepted"]:
                            return propagate(outcome)
                        accum = outcome["value"]
                    return record(accum, decision=decision)
                return propagate(
                    await child(n["using"], "combine", input=value, prev=value)
                )
            return rec
        if op == "workflow":
            depth = env["depth"] + 1
            if depth > min(MAX_DEPTH, n.get("depth", MAX_DEPTH)):
                return record(None, "exhausted")
            value = val("input", env["input"])
            return propagate(
                await child(
                    self.spec["workflows"][n["name"]],
                    n["name"],
                    input=value,
                    depth=depth,
                    steps={},
                    prev=None,
                    last=None,
                )
            )
        if op in ("condition", "branch", "switch", "route"):
            if op in ("condition", "branch"):
                label = "then" if predicate(n["if"], env) else "else"
                chosen = n.get(label)
            else:
                label = str(val("on"))
                chosen = n["cases"].get(label, n.get("default"))
            self.j.decision(self.rid, path, "branch", dict(selected=label))
            return (
                propagate(await child(chosen, "selected"))
                if chosen
                else record(None, "skipped")
            )
        if op in ("loop", "until", "retry"):
            prev = val("input", env.get("prev"))
            count = n["attempts" if op == "retry" else "max"]
            for i in range(count):
                item = await child(n["body"], i, prev=prev, iteration=i)
                prev = item["value"]
                if item.get("terminate"):
                    return propagate(item)
                if op == "retry":
                    if item["accepted"] or i + 1 == count:
                        return propagate(item)
                    await self.delay(
                        self.j.node(self.rid, path + "/" + str(i))["finish"]
                        + n.get("backoff", 0),
                        deadline,
                    )
                elif (
                    not item["accepted"]
                    or "until" in n
                    and predicate(
                        n["until"], {**env, "last": item, "prev": prev, "iteration": i}
                    )
                ):
                    return propagate(item)
            return record(prev, "exhausted") if "until" in n else propagate(item)
        if op in ("fallback", "compensate"):
            result = await child(n["body"], "try")
            if result["accepted"] or result.get("terminate"):
                return propagate(result)
            if op == "fallback":
                if "on" in n and result["state"] not in n["on"]:
                    return propagate(result)
                return propagate(
                    await child(
                        n["otherwise"], "fallback", last=result, prev=result["value"]
                    )
                )
            undo = await child(n["undo"], "undo", last=result, prev=result["value"])
            return {**propagate(result), "compensation": undo}
        if op in ("snapshot", "checkpoint"):
            return record(
                self.j.snapshot(self.rid, path, n["name"], val(default=env["prev"]))
            )
        if op in ("restore", "fork"):
            value = self.j.restore(self.rid, n["name"])
            if op == "fork":
                return propagate(
                    await child(n["body"], "fork", input=value, prev=value)
                )
            return record(value)
        if op == "signal":
            value = val(default=True)
            self.j.control(self.rid, "signal", key=n["name"], value=value)
            return record(value, "signalled")
        if op in ("wait", "approve", "pause"):
            if "seconds" in n:
                await self.delay(start + n["seconds"], deadline)
                return record(
                    None,
                    "timeout" if deadline and time.time() >= deadline else "success",
                )
            key = n.get("name", n.get("signal"))
            signal = self.j.signal(self.rid, key)
            if not signal:
                self.j.decision(
                    self.rid,
                    path,
                    "waiting",
                    dict(key=key, message=n.get("message", "")),
                )
                raise Halt("signal:" + key)
            value = json.loads(signal[0])
            if op == "approve":
                return record(
                    env["prev"],
                    "success" if value is True else "denied",
                    info=dict(human=value is True),
                )
            return record(value, "signalled")
        if op == "cancel":
            self.stop = "cancel"
            raise Halt("cancel")
        if op == "terminate":
            if n.get("state") == "cancelled":
                raise Halt("cancel")
            return record(
                val(default=env["prev"]), n.get("state", "success"), terminate=True
            )
        if op == "machine":
            state = n["start"]
            last = env.get("last")
            prev = env.get("prev")
            for i in range(n["max"]):
                step = n["states"][state]
                last = await child(
                    step["do"], f"{i}-{state}", iteration=i, prev=prev, last=last
                )
                if last.get("terminate"):
                    return propagate(last)
                prev = last["value"]
                transition = self.j.decision(self.rid, path, "transition-" + str(i))
                if not transition:
                    status = self.control()
                    context = {
                        **env,
                        "iteration": i,
                        "last": last,
                        "prev": prev,
                        "elapsed": time.time() - start,
                        "charged": status["charged"],
                        "reserved": status["reserved"],
                        "available": self.scheduler.available(self.pool.values()),
                        "remaining": None
                        if self.r["budget"] is None
                        else self.r["budget"] - status["charged"] - status["reserved"],
                    }
                    on = step.get("on", {})
                    target = next(
                        (
                            r["goto"]
                            for r in step.get("rules", [])
                            if predicate(r["if"], context)
                        ),
                        None,
                    )
                    if target is None:
                        target = on.get(
                            last["state"],
                            on.get(
                                "success" if last["accepted"] else "default",
                                on.get(
                                    "default",
                                    "$done" if last["accepted"] else "$failed",
                                ),
                            ),
                        )
                    transition = self.j.decision(
                        self.rid,
                        path,
                        "transition-" + str(i),
                        dict(
                            source=state,
                            outcome=last["state"],
                            target=target,
                            elapsed=context["elapsed"],
                            charged=context["charged"],
                        ),
                    )
                state = transition["target"]
                if state == "$cancel":
                    self.stop = "cancel"
                    raise Halt("cancel")
                if state == "$done":
                    return (
                        propagate(last)
                        if last["accepted"]
                        else record(prev, handled=last["state"])
                    )
                if state == "$failed":
                    return (
                        record(prev, "failed") if last["accepted"] else propagate(last)
                    )
            return record(prev, "exhausted")
        raise ValueError("Unsupported operation " + op)

    def resume_tail(self, path, recipe):
        if path in self.tails:
            return
        self.tails.add(path)

        async def restore():
            await self.fan(
                recipe["node"],
                recipe["env"],
                path,
                recipe["limits"],
                recipe["deadline"],
                tail=True,
            )

        self.tail_tasks[path] = asyncio.create_task(restore())
        self.background.add(self.tail_tasks[path])

    async def fan(self, n, env, path, limits, deadline, tail=False):
        op = n["op"]
        graph = op == "graph"
        if op in FANS:
            items = (
                resolve(n["items"], env) if "items" in n else list(range(n["count"]))
            )
            if not isinstance(items, list) or len(items) > MAX_TASKS:
                raise ValueError("Invalid fan-out size")
            if op == "partition":
                width = n["parts"]
                items = [
                    items[len(items) * i // width : len(items) * (i + 1) // width]
                    for i in range(width)
                ]
            steps = [n["body"]] * len(items)
            keys = list(map(str, range(len(items))))
        else:
            items = None
            steps = n["steps"]
            keys = [s.get("id", str(i)) for i, s in enumerate(steps)]
        index = {k: i for i, k in enumerate(keys)}
        paths = [path + "/" + k for k in keys]
        total = len(steps)
        weights = [s.get("weight", 1) for s in steps]
        policy = n.get("accept", "first_valid" if op == "race" else "all")
        handling = n.get("outstanding", "cancel" if op == "race" else "drain")
        kind = n.get("collect", "winner" if op == "race" else "values")
        limit = min(n.get("limit", MAX_TASKS), self.r["scope"]["limit"])
        self.j.decision(
            self.rid,
            path,
            "group",
            dict(total=total, policy=policy, outstanding=handling, limit=limit),
        )
        existing = self.j.decision(self.rid, path, "accept")
        records = [None] * total
        waiting = {}
        for i, p in enumerate(paths):
            row = self.j.node(self.rid, p)
            if row and row["record"]:
                records[i] = self.j.result(row)
            else:
                waiting[i] = None
        frozen = existing
        active = {}
        completed = total - len(waiting)
        dirty = True
        failed = any(
            r and (not r["accepted"] or not r["valid"] or r["state"] == "skipped")
            for r in records
        )
        offset = 0

        def check():
            nonlocal frozen, dirty
            if not dirty or frozen:
                return
            dirty = False
            if completed < total and (
                policy == "gather" or policy == "all" and not failed
            ):
                return
            outcome = decide(policy, records, weights=weights)
            if outcome.accepted is not None:
                if handling == "cancel":
                    self.withdrawn.update(paths[i] for i in active.values())
                frozen = self.j.decision(self.rid, path, "accept", asdict(outcome))

        def answer():
            rec = verdict(frozen, records, kind)
            if graph and n.get("return") and rec["accepted"]:
                chosen = records[index[n["return"]]]
                if not chosen or not chosen["accepted"]:
                    return record(None, "partial")
                rec["value"] = chosen["value"]
            return {
                **rec,
                "group": self.j.artifact(records),
                "group_path": path,
                "members": {
                    str(i): key
                    for i, key in enumerate(keys)
                    if records[i] is None and key != str(i)
                },
            }

        async def dispatch(i):
            subenv = env
            if items is not None:
                subenv = {
                    **env,
                    "index": i,
                    "item": items[i],
                    "input": resolve(n["input"], env) if "input" in n else items[i],
                }
            elif graph:
                deps = {k: records[index[k]] for k in steps[i].get("needs", [])}
                if any(not rec["accepted"] for rec in deps.values()):
                    self.j.enter(
                        self.rid,
                        paths[i],
                        steps[i]["op"],
                        {},
                        self.spec.get("max_tasks", MAX_TASKS),
                    )
                    return self.j.finish_node(
                        self.rid,
                        paths[i],
                        record(
                            None, "failed", id=keys[i], info={"blocked": list(deps)}
                        ),
                    )
                subenv = {**env, "steps": deps}
            return await self.node(steps[i], subenv, paths[i], limits, deadline)

        async def pump():
            nonlocal completed, dirty, offset, failed
            try:
                while True:
                    self.control()
                    check()
                    if not frozen or handling != "cancel":
                        while len(active) < limit and waiting:
                            if graph:
                                i = next(
                                    (
                                        i
                                        for i in waiting
                                        if all(
                                            records[index[k]]
                                            for k in steps[i].get("needs", [])
                                        )
                                    ),
                                    None,
                                )
                                if i is None:
                                    break
                            else:
                                while offset not in waiting:
                                    offset += 1
                                i = offset
                            del waiting[i]
                            active[asyncio.create_task(dispatch(i))] = i
                    if not active:
                        if not frozen:
                            raise ValueError("No attainable acceptance decision")
                        break
                    done, _ = await asyncio.wait(
                        active, return_when=asyncio.FIRST_COMPLETED
                    )
                    for task in done:
                        i = active.pop(task)
                        records[i] = task.result()
                        failed |= (
                            not records[i]["accepted"]
                            or not records[i]["valid"]
                            or records[i]["state"] == "skipped"
                        )
                        completed += 1
                        dirty = True
                    check()
                    if (
                        frozen
                        and handling == "continue"
                        and not tail
                        and (waiting or active)
                    ):
                        with self.j.tx():
                            recipe = self.j.artifact(
                                dict(node=n, env=env, limits=limits, deadline=deadline)
                            )
                            self.j.db.execute(
                                "INSERT OR IGNORE INTO tails VALUES(?,?,?)",
                                (self.rid, path, recipe),
                            )
                        self.tails.add(path)
                        return True
            finally:
                if active and (path not in self.tails or tail):
                    if asyncio.current_task().cancelling():
                        for t in active:
                            t.cancel()
                    await asyncio.gather(*active, return_exceptions=True)
            return False

        if "limit" in n:
            self.gates.setdefault(path, asyncio.Semaphore(n["limit"]))
        if not tail and path in self.tails and frozen:
            return answer()
        resume = await pump()
        if resume:

            async def complete():
                nonlocal tail
                tail = True
                await pump()
                self.j.db.execute(
                    "DELETE FROM tails WHERE rid=? AND path=?", (self.rid, path)
                )

            self.tail_tasks[path] = asyncio.create_task(complete())
            self.background.add(self.tail_tasks[path])
        elif tail:
            self.j.db.execute(
                "DELETE FROM tails WHERE rid=? AND path=?", (self.rid, path)
            )
        elif handling == "cancel" and waiting:
            self.j.decision(self.rid, path, "cancel_pending", dict(count=len(waiting)))
        return answer()
