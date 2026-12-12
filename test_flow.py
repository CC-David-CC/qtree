"""Permanent local qualification suite. No network, credentials or production data required."""

import asyncio
import json
import tempfile
import unittest
from pathlib import Path

from qtree_flow import (
    Action,
    Busy,
    Corrupt,
    Engine,
    Output,
    Unconfirmed,
    Worker,
    command,
    decide,
    document,
    git_read,
    validate,
)


def spec(root, **kw):
    return dict(schema=1, name="qualification", version=1, root=root, **kw)


def task(use="identity", **kw):
    return dict(op="task", use=use, **kw)


def val(v, **kw):
    return dict(op="value", value=v, **kw)


def ref(k):
    return {"$": k}


def serial(*steps):
    return dict(op="sequence", steps=list(steps))


class Workflows(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.d = tempfile.TemporaryDirectory()
        self.addCleanup(self.d.cleanup)
        self.start()

    def start(self, **kw):
        self.e = Engine(self.d.name, **kw)
        self.addCleanup(self.e.close)

    async def check(self, node, expected=None, *, state="completed", **kw):
        r = await self.e.execute(spec(node, **kw))
        self.assertEqual(r["state"], state, (r["reason"], r["result"]))
        if expected is not None:
            self.assertEqual(r["result"]["value"], expected)
        return self.e.inspect(r["rid"])

    async def test_serial(self):
        calls = []

        async def square(c, x):
            calls.append(x)
            return x * x

        self.start(actions={"square": Action(square)})
        steps = dict(
            op="map", count=100, body=task("square", validate={"schema": "integer"})
        )
        r = await self.check(
            serial(steps, dict(op="reduce")), sum(i * i for i in range(100))
        )
        self.assertEqual(calls, list(range(100)))
        self.assertEqual(len({t["path"] for t in r["attempts"]}), 100)
        self.assertTrue(
            all(
                a["finish"] <= b["start"]
                for a, b in zip(r["attempts"], r["attempts"][1:])
            )
        )

    async def test_controls(self):
        n = serial(
            val(42),
            dict(op="snapshot", name="a"),
            dict(op="fork", name="a", body=task()),
            dict(op="approve", name="release", validate="human"),
            dict(op="checkpoint", name="b"),
            dict(op="restore", name="a"),
        )
        r = await self.check(n, state="paused")
        self.assertEqual(r["reason"], "signal:release")
        rid = r["rid"]
        self.e.control(rid, "signal", key="release", value=True)
        final = await self.e.run(rid)
        self.assertEqual(final["result"]["value"], 42)
        self.assertEqual(len(self.e.inspect(rid)["attempts"]), 1)

    async def test_machine(self):
        n = dict(
            op="machine",
            start="answer",
            max=3,
            states={
                "answer": {
                    "do": task(input="x", validate={"exact": "y"}),
                    "on": {"invalid": "review"},
                },
                "review": {"do": val("y"), "on": {"success": "$done"}},
            },
        )
        await self.check(n, "y")
        n["states"]["review"]["on"]["success"] = "answer"
        r = await self.check(n, state="failed")
        self.assertEqual(r["result"]["state"], "exhausted")

    async def test_retry(self):
        def flaky(c, data):
            return Output(c.ordinal, receipt=dict(id=c.id, cc=2))

        self.start(actions={"flaky": Action(flaky, quote=lambda w, d: 3)})
        n = task("flaky", retry=2, validate={"exact": 2})
        r = await self.check(n, 2, budget_cc=5)
        self.assertEqual(r["charged"], 4)
        self.assertEqual([a["state"] for a in r["attempts"]], ["invalid", "success"])
        r = await self.check(n, state="failed", budget_cc=4)
        self.assertEqual((r["charged"], r["result"]["state"]), (2, "budget"))

    async def test_recovery(self):
        ledger = {}

        async def write(c, data):
            c.mark(key=c.id)
            ledger[c.id] = Output("settled", receipt={"id": "paid-" + c.id, "cc": 3})
            raise Unconfirmed()

        def recover(c, data):
            return ledger[c.checkpoint["key"]]

        self.start(
            actions={"paid": Action(write, quote=lambda w, d: 5, recover=recover)}
        )
        r = await self.check(task("paid"), state="paused", budget_cc=5)
        self.assertEqual(r["reserved"], 5)
        rid = r["rid"]
        self.e.control(rid, "resume")
        final = await self.e.run(rid)
        self.assertEqual(
            (len(ledger), final["state"], final["charged"], final["reserved"]),
            (1, "completed", 3, 0),
        )
        a = self.e.j.attempts(rid, "root")[0]
        self.e.j.settle(a, a["owner"], json.loads(a["result"]))
        self.assertEqual(self.e.j.run(rid)["charged"], 3)
        with self.assertRaises(Corrupt):
            self.e.j.settle(
                a, a["owner"], dict(json.loads(a["result"]), value="changed")
            )

    async def test_nested_graph(self):
        sub = dict(
            op="pipeline",
            steps=[
                task(),
                dict(
                    op="branch",
                    **{
                        "if": {"eq": [ref("prev"), 1]},
                        "then": val("yes"),
                        "else": val("no"),
                    },
                ),
            ],
        )
        n = dict(
            op="graph",
            steps=[
                dict(op="workflow", name="verify", id="a", input=1),
                val(ref("steps.a.value"), id="b", needs=["a"]),
                val(3, id="c"),
            ],
            **{"return": "b"},
        )
        await self.check(n, "yes", workflows={"verify": sub})
        n["steps"][0]["needs"] = ["b"]
        with self.assertRaises(ValueError):
            document(spec(n))

    async def test_join_rules(self):
        n = dict(
            op="parallel",
            steps=[val(i, id="s" + str(i)) for i in range(5)],
            accept={"quorum": 3},
            outstanding="cancel",
        )
        r = await self.check(n, [0, 1, 2])
        self.assertEqual(r["result"]["decision"]["finished"], 3)
        self.assertEqual(len(r["nodes"]), 4)
        n["outstanding"] = "drain"
        r = await self.check(n, [0, 1, 2])
        self.assertEqual(len(r["nodes"]), 6)
        n["accept"] = "consensus"
        n["outstanding"] = "cancel"
        await self.check(
            dict(op="fallback", body=n, otherwise=val("review"), on=["conflict"]),
            "review",
        )

    async def test_early(self):
        self.start(workers=[Worker("host", slots=2)])
        n = dict(
            op="race",
            steps=[
                serial(dict(op="wait", seconds=0.04), val("late")),
                val("invalid", validate={"exact": "correct"}),
                val("correct"),
                val("never"),
            ],
        )
        r = await self.check(n, "correct")
        self.assertEqual(r["result"]["decision"]["indices"], [2])
        self.assertNotIn("root/3", {x["path"] for x in r["nodes"]})

    async def test_continue(self):
        gate = asyncio.Event()

        async def run(c, data):
            if data == "slow":
                await asyncio.wait_for(gate.wait(), 2)
            if data == "next":
                gate.set()
            return data

        self.start(workers=[Worker("host", slots=2)], actions={"job": Action(run)})
        race = dict(
            op="race",
            steps=[task("job", input="slow"), task("job", input="fast")],
            outstanding="continue",
        )
        r = await self.check(serial(race, task("job", input="next")), "next")
        self.assertEqual(len(r["receipts"]), 3)
        self.assertEqual(r["nodes"][1]["record"]["value"], "fast")
        self.assertEqual(list(self.e.j.db.execute("SELECT * FROM tails")), [])

    async def test_selection(self):
        async def echo(c, data):
            return c.worker.id

        self.start(
            workers=[Worker(c, host=c) for c in "ABCD"], actions={"id": Action(echo)}
        )
        for selection, count in (
            ("one", 1),
            ("many", 2),
            ("all", 4),
            ("eligible", 4),
            ("weighted", 3),
        ):
            n = task("id", select=selection)
            if count in (2, 3):
                n["count"] = count
            r = await self.check(n)
            self.assertEqual(len({a["worker"] for a in r["attempts"]}), count)
        self.e.j.capacity("B", 0)
        await self.check(task("id", select="eligible", collect="count"), 3)
        await self.check(
            task("id", resources={"workers": ["B"]}, wait_for_slot=0), state="failed"
        )

    async def test_distribution(self):
        for op in ("fanout", "map", "scatter", "broadcast", "foreach"):
            n = dict(op=op, count=3, body=task())
            for join in ("fanin", "join", "barrier"):
                await self.check(serial(n, dict(op=join)), [0, 1, 2])
        await self.check(
            dict(op="partition", items=list("ABCD"), parts=2, body=task()),
            [["A", "B"], ["C", "D"]],
        )
        await self.check(
            serial(val([{"a": 1}, {"b": 2}]), dict(op="merge")), {"a": 1, "b": 2}
        )
        await self.check(
            serial(val([{"a": 1}, {"a": 2}]), dict(op="merge")), state="failed"
        )
        r = await self.check(serial(val([1, 2]), dict(op="gather")))
        self.assertEqual([x["value"] for x in r["result"]["value"]], [1, 2])

    async def test_control_operators(self):
        for op in ("switch", "route"):
            await self.check(
                dict(op=op, on="x", cases={"x": val("right")}, default=val("wrong")),
                "right",
            )
        await self.check(
            {"op": "condition", "if": False, "then": val(0), "else": val(1)}, 1
        )
        for op in ("until", "loop"):
            await self.check(
                dict(
                    op=op,
                    max=4,
                    body=val(ref("iteration")),
                    until={"eq": [ref("prev"), 2]},
                ),
                2,
            )
        await self.check(
            dict(
                op="retry",
                attempts=3,
                body=val(ref("iteration"), validate={"exact": 1}),
            ),
            1,
        )
        fail = val("wrong", validate={"exact": "right"})
        r = await self.check(
            dict(op="compensate", body=fail, undo=val("restored")), state="failed"
        )
        self.assertEqual(r["result"]["compensation"]["value"], "restored")
        await self.check(
            serial(dict(op="signal", name="x", value=1), dict(op="wait", signal="x")), 1
        )
        await self.check(serial(dict(op="terminate", value=1), val(2)), 1)
        await self.check(dict(op="cancel"), state="cancelled")
        r = await self.check(dict(op="pause", name="decision"), state="paused")
        self.e.control(r["rid"], "signal", key="decision", value=1)
        self.assertEqual((await self.e.run(r["rid"]))["result"]["value"], 1)

    async def test_dynamic(self):
        running = 0
        peaks = []

        async def job(c, x):
            nonlocal running
            running += 1
            peaks.append(running)
            await asyncio.sleep(0.005)
            running -= 1
            if x == 1:
                self.e.control(c.run, "limit", value=4)
            if x == 10:
                self.e.control(c.run, "limit", value=2)
            return x

        self.start(workers=[Worker("pool", 4)], actions={"job": Action(job)})
        n = dict(op="map", count=30, body=task("job"))
        r = self.e.preview(spec(n))
        rid = r["rid"]
        self.e.approve(rid, r["proof"])
        self.e.control(rid, "limit", value=1)
        row = await self.e.run(rid)
        self.assertEqual(row["result"]["value"], list(range(30)))
        self.assertEqual(max(peaks), 4)
        self.assertEqual(len(self.e.inspect(rid)["attempts"]), 30)

    async def test_commands(self):
        import subprocess
        import sys

        folder = Path(self.d.name)

        def git(*args):
            subprocess.check_call(["git", *args], cwd=folder, stdout=subprocess.DEVNULL)

        git("init", "-q")
        (folder / "source.txt").write_text("line1\nline2\n")
        git("add", "source.txt")
        git(
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.invalid",
            "commit",
            "-qm",
            "source",
        )
        self.start(
            actions={
                "source": git_read(folder, "HEAD", ["source.txt"]),
                "test": command([sys.executable, "-c", "print(1)"], folder, tests=True),
            }
        )
        await self.check(
            task(
                "source", input={"path": "source.txt", "line": 2}, validate="evidence"
            ),
            "line2",
        )
        await self.check(task("test", validate={"and": ["tests", "evidence"]}))

    async def test_crash(self):
        started = asyncio.Event()

        async def interrupt(c, x):
            c.mark(external=c.id)
            started.set()
            await asyncio.Event().wait()

        def recover(c, x):
            return Output(c.id, receipt=dict(id=c.id, cc=1))

        self.start(
            actions={"pay": Action(interrupt, quote=lambda w, d: 1, recover=recover)}
        )
        r = self.e.preview(spec(task("pay")))
        rid = r["rid"]
        self.e.approve(rid, r["proof"])
        worker = asyncio.create_task(self.e.run(rid))
        await started.wait()
        with self.assertRaises(Busy):
            await self.e.run(rid)
        worker.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await worker
        final = await self.e.run(rid)
        self.assertEqual(final["charged"], 1)
        self.assertEqual(len(self.e.inspect(rid)["attempts"]), 1)


class Policies(unittest.TestCase):
    def test_rules(self):
        rows = [
            dict(
                success=True,
                accepted=i != 0,
                id="s" + str(i),
                worker="w" + str(i),
                role="r" + str(i),
                seq=i,
                value="good" if i > 1 else "bad",
                cc=5 - i,
                score=i % 3,
            )
            for i in range(5)
        ]
        for rule, ids in (
            ("first_valid", [1]),
            ("first_success", [0]),
            ("any", [1]),
            ("majority", [2, 3, 4]),
            ("cheapest", [4]),
            ("best", [2]),
            ({"minimum": 3}, [1, 2, 3]),
            ({"percent": 80}, [1, 2, 3, 4]),
            ({"workers": ["w3"]}, [3]),
            ({"roles": ["r2"]}, [2]),
            ({"required": ["s4"]}, [4]),
            ({"weighted": 60}, [2, 3, 4]),
            ({"and": [{"not": "all"}, {"or": ["majority", "any"]}]}, [1, 2, 3, 4]),
        ):
            d = decide(rule, rows)
            self.assertTrue(d.accepted, rule)
            self.assertEqual(list(d.indices), ids, rule)
        for rule in ("all", "consensus", {"weighted": 70}, {"quorum": 5}):
            self.assertFalse(decide(rule, rows).accepted)
        self.assertIsNone(decide("majority", rows[:3] + [None, None]).accepted)
        self.assertFalse(decide("majority", rows[:2] + [None]).accepted)

    def test_validation(self):
        shape = {
            "type": "object",
            "properties": {"value": "integer"},
            "additionalProperties": False,
            "required": ["value"],
        }
        self.assertFalse(validate({"schema": shape}, {"value": True}, {}, {}, {})[0])
        self.assertFalse(validate("evidence", {"verified": True}, {}, {}, {})[0])
        rule = {
            "and": [
                {"confidence": 0.5},
                "model",
                {"schema": shape},
                {"or": [{"not": "human"}, {"custom": "ok"}]},
            ]
        }
        self.assertTrue(
            validate(
                rule,
                {"value": 2},
                {"confidence": 0.7, "model": True},
                {},
                {"ok": lambda *args: True},
            )[0]
        )


class Durability(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)

    def engine(self, **kw):
        e = Engine(self.root, **kw)
        self.addCleanup(e.close)
        return e

    async def test_transfer_integrity(self):
        from qtree_flow.transfer import activate, export_project, import_project

        source = self.engine()
        definition = spec(
            serial(
                val("pinned"),
                dict(op="checkpoint", name="p"),
                dict(op="approve", name="check"),
                dict(op="restore", name="p"),
            )
        )
        r = await source.execute(definition, project="test")
        rid = r["rid"]
        archive = export_project(self.root, "test")
        with self.assertRaises(ValueError):
            source.control(rid, "resume")
        with self.assertRaises(Corrupt):
            import_project(self.root / "new", "test", {**archive, "digest": "bad"})
        import_project(self.root / "new", "test", archive)
        with Engine(self.root / "new") as e:
            with self.assertRaises(ValueError):
                e.control(rid, "resume")
            activate(self.root / "new", "test")
            e.control(rid, "signal", key="check", value=True)
            self.assertEqual((await e.run(rid))["result"]["value"], "pinned")

    async def test_corrupt_snapshot(self):
        e = self.engine()
        r = await e.execute(
            spec(
                serial(
                    dict(op="checkpoint", name="a", value="secret"),
                    dict(op="pause", name="gate"),
                )
            )
        )
        e.j.db.execute(
            "UPDATE artifacts SET body='null' WHERE hash IN (SELECT hash FROM snapshots)"
        )
        with self.assertRaises(Corrupt):
            e.j.restore(r["rid"], "a")

    async def test_reassignment_and_delay(self):
        from qtree_flow import Refused

        def worker(c, x):
            if c.worker.id == "primary":
                raise Refused("Restarting")
            return c.worker.id

        e = self.engine(
            workers=[Worker("primary", priority=100), Worker("backup")],
            actions={"work": Action(worker)},
        )
        r = await e.execute(spec(task("work", retry=1)))
        trace = e.inspect(r["rid"])
        self.assertEqual(
            [a["worker"] for a in trace["attempts"]], ["primary", "backup"]
        )
        self.assertEqual(len({a["path"] for a in trace["attempts"]}), 1)
        e.j.capacity("backup", 0)
        asyncio.get_running_loop().call_later(0.025, e.j.capacity, "backup", 1)
        r = await e.execute(
            spec(task("work", resources={"workers": ["backup"]}, wait_for_slot=2))
        )
        self.assertEqual(r["result"]["value"], "backup")

    async def test_stage_and_attempt_limits(self):
        def work(c, x):
            return Output("ok", receipt={"id": c.id, "cc": c.ceiling})

        e = self.engine(
            actions={"work": Action(work, quote=lambda w, d: 10, bounded=True)}
        )
        n = dict(op="map", count=3, budget_cc=7, body=task("work", max_cc=4))
        r = await e.execute(spec(n, budget_cc=20))
        self.assertEqual(r["charged"], 4)
        self.assertEqual(r["state"], "failed")
        self.assertEqual(len(e.inspect(r["rid"])["receipts"]), 1)
        self.assertEqual(r["scope"]["costs"]["upper_cc"], 7)
        r = await e.execute(
            spec(
                dict(
                    op="fallback",
                    body=task("work", task_cc=2),
                    on=["budget"],
                    otherwise=val("free"),
                )
            )
        )
        self.assertEqual(
            (r["state"], r["charged"], r["result"]["value"]), ("completed", 0, "free")
        )

    async def test_real_concurrency_and_protected_approval(self):
        from qtree_flow.scale import exercise

        self.assertEqual((await exercise(self.root, 40, 10))["peak"], 10)
        e = self.engine()
        r = e.preview(spec(task()))
        with self.assertRaises(ValueError):
            e.approve(r["rid"], "wrong")
        self.assertEqual(e.inspect(r["rid"])["attempts"], [])
        with self.assertRaises(Busy):
            await e.run(r["rid"])
        e.approve(r["rid"], r["proof"])
        with self.assertRaises(ValueError):
            e.control(r["rid"], "limit", value=5)
        e.j.db.execute("UPDATE runs SET budget=99 WHERE rid=?", (r["rid"],))
        with self.assertRaises(Corrupt):
            await e.run(r["rid"])

    async def test_late_and_cancel(self):
        entered = asyncio.Event()

        async def work(c, x):
            entered.set()
            await asyncio.sleep(0.035)
            return Output("delayed", receipt=dict(id=c.id, cc=5))

        e = self.engine(actions={"paid": Action(work, quote=lambda w, d: 6)})
        r = await e.execute(spec(task("paid", timeout=0.01)))
        self.assertEqual((r["result"]["state"], r["charged"]), ("timeout", 5))
        entered.clear()
        r = e.preview(spec(dict(op="map", count=8, body=task("paid"))))
        rid = r["rid"]
        e.approve(rid, r["proof"])
        run = asyncio.create_task(e.run(rid))
        await entered.wait()
        e.control(rid, "cancel")
        final = await run
        self.assertEqual(
            (final["charged"], final["reserved"], final["state"]), (5, 0, "cancelled")
        )

    async def test_early_cancel_prevents_undispatched_work(self):
        calls = []

        async def act(c, x):
            calls.append(x)
            return x

        e = self.engine(workers=[Worker("slot")], actions={"act": Action(act)})
        r = await e.execute(
            spec(
                dict(
                    op="race",
                    steps=[
                        task("act", input=1),
                        serial(dict(op="wait", seconds=0.02), task("act", input=2)),
                    ],
                )
            ),
            limit=2,
        )
        self.assertEqual((r["result"]["value"], calls), (1, [1]))

    async def test_rejection_and_explicit_recovery(self):
        def decision(c, x):
            return Output(x, info=dict(confidence=0.2))

        e = self.engine(actions={"rank": Action(decision)})
        n = dict(
            op="machine",
            start="start",
            max=2,
            states={
                "start": dict(
                    do=task("rank", validate={"confidence": 0.8}),
                    on=dict(confidence="ask"),
                ),
                "ask": dict(
                    do=dict(op="approve", name="human"),
                    on=dict(denied="$failed", success="$done"),
                ),
            },
        )
        r = await e.execute(spec(n))
        self.assertEqual(r["reason"], "signal:human")
        e.control(r["rid"], "signal", key="human", value=False)
        self.assertEqual((await e.run(r["rid"]))["state"], "failed")

    async def test_recursion(self):
        entry = dict(op="workflow", name="child", depth=3)
        e = self.engine()
        r = await e.execute(spec(entry, workflows={"child": entry}))
        self.assertEqual(r["result"]["state"], "exhausted")
        self.assertEqual(r["node_count"], 4)

    async def test_unacknowledged_no_recovery(self):
        from qtree_flow import Unconfirmed

        calls = []

        def pay(c, v):
            calls.append(c.id)
            raise Unconfirmed("API unreachable")

        e = self.engine(actions={"pay": Action(pay, quote=lambda w, d: 8)})
        row = await e.execute(spec(task("pay", retry=3)))
        for _ in range(2):
            e.control(row["rid"], "resume")
            row = await e.run(row["rid"])
        self.assertEqual((row["state"], row["reserved"], len(calls)), ("paused", 8, 1))

    async def test_dynamic_stage_limit(self):
        from collections import Counter

        concurrent = Counter()
        peak = []

        async def dispatch(c, v):
            concurrent["open"] += 1
            peak.append(concurrent["open"])
            await asyncio.sleep(0.01)
            concurrent["open"] -= 1
            return v

        e = self.engine(
            workers=[Worker("pool", 8)], actions={"worker": Action(dispatch)}
        )
        r = await e.execute(
            spec(
                dict(
                    op="parallel",
                    limit=2,
                    steps=[
                        dict(op="map", count=5, body=task("worker")) for _ in range(3)
                    ],
                )
            )
        )
        self.assertEqual((r["state"], max(peak)), ("completed", 2))


class PlacementBoundaries(unittest.TestCase):
    def test_intersection_not_raw_discovery(self):
        from unittest.mock import Mock, patch

        from qtree_flow.webos import discover

        q = Mock()

        def group(host):
            return dict(
                id="qwen4-" + host + "-gpu",
                worker_group=dict(
                    host=host,
                    processor="gpu",
                    maintenance=False,
                    slots=1,
                    context_tokens=1024,
                    cc_per_1000={"input": 1},
                ),
            )

        q.discovery.return_value = [group("good"), group("excluded"), group("other")]
        q.load_registry.return_value = dict(
            discovered=True, models=[group("good"), group("other")]
        )
        with patch(
            "fleet_config.load", return_value=Mock(inference_hosts={"good", "excluded"})
        ):
            self.assertEqual([w.host for w in discover(q)], ["good"])
        q.load_registry.assert_called_once_with(q.discovery.return_value)
        q.load_registry.return_value["discovered"] = False
        with self.assertRaises(ValueError):
            discover(q)


class Accounting(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.root = Path(t.name)
        self.addCleanup(t.cleanup)

    async def test_audit_and_failure_after_payment(self):
        import sqlite3
        from unittest.mock import patch

        from qtree_flow.audit import audit

        work = {}

        def invoke(c, x):
            work[c.id] = Output(123, receipt=dict(cc=2, id=c.id))
            return work[c.id]

        with Engine(
            self.root,
            actions={
                "bill": Action(
                    invoke, quote=lambda *_: 3, recover=lambda c, x: work[c.id]
                )
            },
        ) as e:
            row = e.preview(spec(task("bill")))
            rid = row["rid"]
            e.approve(rid, row["proof"])
            with patch.object(
                e.j,
                "settle",
                side_effect=sqlite3.OperationalError("database or disk is full"),
            ):
                with self.assertRaises(sqlite3.OperationalError):
                    await e.run(rid)
            self.assertEqual(audit(e.j, rid)["reserved"], 3)
            await e.run(rid)
            self.assertEqual(len(work), 1)
            self.assertEqual(audit(e.j, rid)["charged"], 2)
            e.j.db.execute("UPDATE receipts SET cost=0")
            with self.assertRaises(Corrupt):
                audit(e.j, rid)

    async def test_interrupted_competitor(self):
        async def run(c, v):
            await asyncio.sleep(0.007)
            return v

        with Engine(self.root, actions={"work": Action(run)}) as e:
            definition = spec(dict(op="map", count=7, body=task("work")))
            a, b = await asyncio.gather(
                e.execute(definition, project="one"),
                e.execute(definition, project="two"),
            )
            self.assertEqual(a["state"], b["state"])
            self.assertEqual(a["state"], "completed")
            attempts = e.j.db.execute(
                "SELECT start,finish FROM attempts ORDER BY start"
            ).fetchall()
            self.assertEqual(len(attempts), 14)
            self.assertTrue(
                all(a["finish"] <= b["start"] for a, b in zip(attempts, attempts[1:]))
            )

    async def test_objectives(self):
        from qtree_flow.schedule import Scheduler

        a = Worker(
            "local",
            slots=4,
            quality=0.2,
            reliability=0.9,
            seconds=3,
            checkpoints=("copy",),
            memory=20,
        )
        b = Worker("other", slots=1, quality=0.9, reliability=0.3, seconds=1)
        with Engine(self.root, workers=[a, b]) as e:
            for metric, expected in {
                "economy": b,
                "latency": b,
                "throughput": a,
                "quality": b,
                "reliability": a,
                "locality": a,
            }.items():
                ranked = Scheduler(e.j).rank(
                    [(a, 10), (b, 5)],
                    "job",
                    dict(local="copy", objective=metric),
                    "seed",
                )
                self.assertEqual(ranked[0][1], expected)
            self.assertFalse(b.handles("local", dict(memory=1)))
            self.assertFalse(a.handles("local", dict(avoid=["local"])))
            self.assertTrue(a.handles("local", dict(memory=1, workers=["local"])))

    async def test_parallel_approval(self):
        from qtree_flow import load

        with Engine(self.root) as e:
            r = await e.execute(
                load(Path(__file__).parent / "examples/flows/approval.json"),
                params={"ticket": 13},
            )
            e.control(r["rid"], "signal", key="review", value=True)
            r = await e.run(r["rid"])
            self.assertEqual(r["result"]["value"], {"ticket": 13})

    async def test_application_adapters(self):
        from unittest.mock import AsyncMock, patch

        from qtree_flow.backends import codex_readonly, model_review

        mock = AsyncMock(return_value='{"accept":true,"reason":"Referenced source"}')
        with (
            patch("team_engine.openai", mock),
            Engine(
                self.root,
                actions={"judge": model_review(codex_readonly())},
                workers=[Worker("codex", capabilities=("openai",))],
            ) as e,
        ):
            r = await e.execute(
                spec(task("judge", input="Review a synthetic answer", validate="model"))
            )
            self.assertEqual(r["state"], "completed")
            mock.return_value = "not structured"
            r = await e.execute(spec(task("judge", input="Review", validate="model")))
            self.assertEqual(r["result"]["state"], "invalid")
            r = await e.execute(spec(task("judge", input="Review"), budget_cc=100))
            self.assertEqual(r["result"]["state"], "budget")
            self.assertEqual(mock.await_count, 2)

    async def test_simulation_and_validation(self):
        def reject(*args):
            raise AssertionError("Real side effect")

        with Engine(
            self.root, actions={"job": Action(reject, quote=lambda *_: 3)}
        ) as e:
            n = dict(op="broadcast", count=4, input="same", body=task("job"))
            r = await e.execute(spec(n), simulate=True)
            self.assertEqual(r["charged"], 12)
            self.assertEqual(r["result"]["value"], ["same"] * 4)
            self.assertEqual(len(e.inspect(r["rid"])["receipts"]), 4)
        for n in [
            dict(op="branch", then=val(1), **{"if": {"nonsense": 0}}),
            task("shell", argv="no"),
            task(select="many"),
            dict(op="loop", body=task()),
            task(validate={"schema": "unknown"}),
        ]:
            with self.assertRaises(ValueError):
                document(spec(n))


class JoinRecovery(unittest.IsolatedAsyncioTestCase):
    async def test_barrier_after_release(self):
        with (
            tempfile.TemporaryDirectory() as d,
            Engine(d, workers=[Worker("local", 2)]) as e,
        ):
            race = dict(
                op="race",
                outstanding="continue",
                steps=[
                    val("early", id="fast"),
                    serial(dict(op="wait", seconds=0.025), val("late")),
                    val("other", id="named"),
                ],
            )
            result = await e.execute(spec(serial(race, dict(op="barrier"))))
            self.assertEqual(result["result"]["value"], ["early", "late", "other"])
            race["outstanding"] = "cancel"
            result = await e.execute(spec(serial(race, dict(op="gather"))), limit=1)
            self.assertEqual(
                [a["state"] for a in result["result"]["value"]],
                ["success", "cancelled", "cancelled"],
            )
