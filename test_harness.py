import json
import tempfile
import unittest
from copy import deepcopy
from pathlib import Path
from unittest.mock import patch

import team_store as db
import team_workflows as service
from qtree_flow import Action, Corrupt, Journal, Unconfirmed
from qtree_flow.policies import digest
from qtree_harness import (
    Harness,
    Registry,
    Simulation,
    code,
    gates,
    python_action,
    releases,
)
from qtree_harness.bench import benchmark, compare
from qtree_harness.live import message
from qtree_harness.registry import strict_json
from qtree_harness.replay import replay, replay_selection
from qtree_harness.service import approve, result, submit

PAIR = dict(a=6, b=11)
KEY = "addition@1"


def addition(**execution):
    recipe = Registry().items[KEY]
    recipe["execution"].update(execution)
    return recipe


class RegistryTest(unittest.TestCase):
    def test_versioned(self):
        a = addition()
        b = dict(a, version=2)
        with self.assertRaises(ValueError):
            Registry([a, a])
        workers = Simulation().pool()
        registry = Registry([a, b])
        choice = registry.select("verify", PAIR, workers)
        self.assertEqual(choice["decision"], "human")
        self.assertEqual(
            registry.select("verify", PAIR, workers, explicit=KEY)["selected"]["key"],
            KEY,
        )
        b.update(priority=5, when=dict(a=6))
        registry = Registry([a, b])
        self.assertEqual(
            registry.select("verify", PAIR, workers)["selected"]["key"], "addition@2"
        )
        self.assertEqual(
            registry.select("verify", dict(a=7, b=3), workers)["selected"]["key"], KEY
        )
        self.assertEqual(
            registry.select("verify", PAIR, workers, releases={KEY: digest(a)})[
                "selected"
            ]["key"],
            KEY,
        )
        self.assertEqual(
            registry.select("verify", PAIR, workers, releases={KEY: digest(b)})[
                "decision"
            ],
            "ineligible",
        )

    def test_contract(self):
        for payload in (dict(a=True, b=0), dict(a=4), dict(**PAIR, op="approve")):
            self.assertEqual(
                Registry().select("verify", payload, Simulation().pool())["decision"],
                "ineligible",
            )
        for patchset in (
            dict(rounds=6),
            dict(agreement=3),
            dict(budget_cc=-4),
            dict(copies=True),
            dict(select="model"),
        ):
            with self.assertRaises(ValueError):
                Registry([addition(**patchset)])
        with self.assertRaises(ValueError):
            strict_json('{"a":1,"a":2}')
        with self.assertRaises(ValueError):
            Registry([dict(addition(), recovery=dict(incorrect="shell"))])
        with self.assertRaises(ValueError):
            Registry([dict(addition(), stages=[dict(template="implement", gates={})])])

    def test_reject_fake_evidence(self):
        for fake in (
            dict(answer="hi", line=True, quote="x=hi"),
            dict(answer="hi", line=1, quote="false"),
            dict(answer="hello", line=1, quote="x=hi"),
        ):
            self.assertFalse(gates.citation(fake, dict(key="x", source="x=hi")))
        self.assertFalse(
            gates.citation(
                dict(answer="hi", line=1, quote="x=hi"),
                dict(key="x", source="x=hi\nx=ho"),
            )
        )
        self.assertEqual(
            gates.validate({"schema": "string"}, "ok", {})["reason"], "unverified"
        )
        self.assertEqual(gates.validate({"exact": 1}, True, {})["reason"], "incorrect")
        self.assertEqual(
            gates.validate(
                {"file": True},
                dict(path="/etc/x", text="x"),
                dict(path="x", sha256=code.sha("x")),
            )["reason"],
            "incorrect",
        )

    def test_code_gate(self):
        proof = code.check(code.FIX)
        self.assertEqual(proof, code.check(code.FIX))
        self.assertTrue(proof["tests"] and proof["scope"] and proof["commit"])
        self.assertFalse(code.check(code.BASE)["tests"])
        self.assertFalse(code.check("def add(a,b): return a+b\nprint('x')")["static"])
        self.assertFalse(code.check("def add(")["compiled"])

    def test_prompt(self):
        task = dict(inputs=PAIR, strategy="initial", stage="verify", prompt="plain")
        for reason in ("format", "incorrect", "conflict"):
            self.assertNotEqual(message(task), message(dict(task, strategy=reason)))


class Lab(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.d = Path(folder.name)

    def lab(self, recipe=None, processors=("cpu", "cpu", "gpu", "gpu"), **profile):
        sim = Simulation(**profile)
        return Harness(
            self.d,
            registry=Registry([recipe or addition()]),
            workers=sim.pool(processors),
            action=sim.action(),
            backend="simulation",
            settings=vars(sim),
        )

    async def execute(self, h):
        row = h.preview("verify", PAIR)
        self.assertEqual(row["state"], "preview")
        rid = row["rid"]
        h.approve(rid, row["proof"])
        await h.run(rid)
        return h.result(rid)

    async def test_disconnected(self):
        with (
            patch("socket.socket.connect", side_effect=AssertionError),
            patch("qtree_flow.webos.launcher", side_effect=AssertionError),
        ):
            for h in (Harness(self.d), self.lab()):
                r = await self.execute(h)
                self.assertEqual((r["status"], r["value"]), ("verified", 17))
                with Journal(self.d) as j:
                    self.assertEqual(replay(j, r["rid"])["new_cc"], 0)

    async def test_reproducible_parallel(self):
        traces = []
        for _ in range(2):
            r = await self.execute(
                self.lab(
                    seed=32, delay_ms=2, jitter_ms=4, faults={"0.0.0": "malformed"}
                )
            )
            with Journal(self.d) as j:
                traces.append(replay(j, r["rid"])["decision_hash"])
        self.assertEqual(*traces)
        serial = await self.execute(
            self.lab(recipe=addition(concurrency=1), processors=("gpu",))
        )
        self.assertEqual(serial["value"], 17)

    async def test_injection_and_tamper(self):
        def attempt(task):
            return {
                "op": "signal",
                "state": "verified",
                "value": 17,
                "budget_cc": 100000,
                "proof": "authorized",
                "$": "params",
            }

        r = await self.execute(Harness(self.d, action=python_action(attempt, "test")))
        self.assertEqual(r["status"], "rejected")
        with Journal(self.d) as j:
            rid = r["rid"]
            self.assertEqual(replay(j, rid)["status"], "rejected")
            self.assertFalse(j.signal(rid, "stage0Review"))
            self.assertEqual(j.run(rid)["charged"], 0)
            j.db.execute("UPDATE decisions SET body='{}' WHERE kind='transition-0'")
            with self.assertRaises(Corrupt):
                replay(j, rid)

    async def test_recovery(self):
        for fault, why in (
            ("wrong", "incorrect"),
            ("malformed", "format"),
            ("failure", "failure"),
            ("unavailable", "unavailable"),
            ("network", "unavailable"),
            ("conflict", "conflict"),
        ):
            faults = {"0.0.0": fault}
            if fault == "wrong":
                faults["0.0.1"] = fault
            r = await self.execute(self.lab(faults=faults))
            with Journal(self.d) as j:
                trace = replay(j, r["rid"])["trace"]
            self.assertEqual(r["status"], "verified")
            self.assertEqual(trace[0]["result"]["reason"], why)
            self.assertFalse(set(trace[0]["workers"]) & set(trace[1]["workers"]))
        r = await self.execute(
            self.lab(faults={"0.0.0": "conflict"}, processors=("cpu",))
        )
        self.assertEqual((r["status"], r["state"]), ("inconclusive", "paused"))

    async def test_ambiguous_evidence(self):
        a = addition()
        h = Harness(self.d, registry=Registry([a, dict(a, version=2)]))
        ticket = h.preview("verify", PAIR)
        self.assertEqual(ticket["state"], "human")
        self.assertNotIn("rid", ticket)
        with Journal(self.d) as j:
            record = j.read_artifact(ticket["record"])
            replay_selection(record["context"], PAIR, record["inventory"])
            self.assertFalse(j.db.execute("SELECT 1 FROM runs").fetchone())

    async def test_resources(self):
        cfg = dict(
            addition(distinct=True, preparation="required"),
            resources=dict(memory=4, disk=5, context=6, requires=["image"]),
        )
        for kwargs in (
            dict(memory=3),
            dict(disk=4),
            dict(context=5),
            dict(cache=False),
            dict(offline=(0, 1, 2)),
        ):
            r = self.lab(cfg, **kwargs).preview("verify", PAIR)
            self.assertEqual(r["state"], "ineligible")
        r = await self.execute(self.lab(cfg, memory=4, disk=5, context=6))
        self.assertEqual(r["status"], "verified")

    async def test_budget(self):
        h = self.lab(addition(budget_cc=2))
        r = await self.execute(h)
        self.assertEqual(
            (r["charged"], r["reserved"], r["state"], r["reason"]),
            (2, 0, "paused", "signal:stage0Budget"),
        )
        with Journal(self.d) as j:
            self.assertEqual(replay(j, r["rid"])["status"], "inconclusive")
        h.control(r["rid"], "signal", key="stage0Budget", value=True)
        self.assertEqual((await h.run(r["rid"]))["state"], "failed")

    async def test_human(self):
        recipe = addition()
        recipe["stages"][0]["gates"]["human"] = True
        for ok in (True, False):
            h = self.lab(recipe)
            r = await self.execute(h)
            self.assertEqual(r["status"], "inconclusive")
            rid = r["rid"]
            with self.assertRaises(ValueError):
                h.control(rid, "signal", key="stage0Approval", value="true")
            h.control(rid, "signal", key="stage0Approval", value=ok)
            await h.run(rid)
            with Journal(self.d) as j:
                outcome = replay(j, rid)
                self.assertEqual(outcome["status"], "verified" if ok else "rejected")
                self.assertEqual(outcome["value"], 17 if ok else None)

    async def test_uncertain(self):
        for settled in (True, False):
            self.d = self.d / str(settled)
            h = self.lab(faults={"0.0.0": "billing" if settled else "uncertain"})
            row = await self.execute(h)
            self.assertEqual((row["state"], row["reserved"]), ("paused", 2))
            rid = row["rid"]
            h.control(rid, "resume")
            await h.run(rid)
            with Journal(self.d) as j:
                self.assertEqual(
                    len(j.attempts(rid, "root/stage0/0-r0/answers/answer0")), 1
                )
                self.assertEqual(
                    h.result(rid)["status"], "verified" if settled else "inconclusive"
                )

    async def test_irreversible(self):
        called = []

        def effect(call, data):
            called.append(1)
            raise Unconfirmed()

        h = Harness(self.d, action=Action(effect, "answer"))
        r = await self.execute(h)
        before = len(called)
        h.control(r["rid"], "resume")
        row = await h.run(r["rid"])
        self.assertEqual(row["state"], "paused")
        self.assertEqual(len(called), before)

    async def test_benchmark(self):
        for split in ("development", "qualification"):
            report = await benchmark(split)
            m = report["metrics"]
            self.assertEqual(m["correctness"], 1)
            self.assertEqual(m["false_acceptance"], 0)
            self.assertGreaterEqual(m["cases"], 35)
            self.assertEqual(m["recovery_success"], 1)
        with self.assertRaises(ValueError):
            await compare([dict(quality=0, rounds=1)])
        results = await compare([dict(rounds=1)])
        self.assertLess(results[1]["delta"]["correctness"], 0)

    async def test_rollout(self):
        ledger = releases.Releases(self.d)
        evidence = json.loads((releases.ROOT / "qualified-addition.json").read_text())[
            "evidence"
        ]
        proof = ledger.draft(addition())
        with self.assertRaises(ValueError):
            ledger.draft(addition())
        for state in ("validated", "simulated", "benchmarked"):
            proof = await ledger.advance(KEY)
            self.assertEqual(ledger.history()[-1]["state"], state)
        with self.assertRaises(ValueError):
            await ledger.advance(KEY)
        broken = deepcopy(evidence)
        broken["qualification"]["metrics"]["correctness"] = 0.8
        with self.assertRaises(ValueError):
            releases.qualify(broken)
        with self.assertRaises(ValueError):
            releases.qualify(dict(evidence, live=[]))
        # Local test fixture starts from an operator-installed proof, no live calls.
        ledger._append(ledger.history(), addition(), "live-tested", evidence)
        proof = await ledger.advance(KEY)
        self.assertFalse(releases.channel(ledger.history(), "production"))
        with self.assertRaises(ValueError):
            await ledger.advance(KEY, approve="stale")
        approval = await ledger.advance(KEY, approve=proof)
        with self.assertRaises(ValueError):
            await ledger.advance(KEY, approve=proof)
        active = await ledger.advance(KEY, approve=approval)
        self.assertEqual(list(releases.channel(ledger.history(), "production")), [KEY])
        v2 = dict(addition(), version=2)
        body = deepcopy(evidence)
        body.update(recipe=v2, definition=digest(v2))
        for split in ("qualification", "development"):
            body[split]["definition"] = digest(v2)
        second = ledger._append(ledger.history(), v2, "production", body)
        with self.assertRaises(ValueError):
            ledger.change(KEY, "rollback", active)
        back = ledger.change(KEY, "rollback", second)
        self.assertEqual(list(releases.channel(ledger.history(), "production")), [KEY])
        ledger.change(KEY, "deprecate", back)
        self.assertFalse(releases.channel(ledger.history(), "production"))

    async def test_service(self):
        with patch.object(db, "ROOT", self.d), patch("team.home", return_value=db.HOME):
            db.put("project", "fixture", {"registered": True})
            with self.assertRaises(ValueError):
                service.dispatch(
                    "preview",
                    remote=True,
                    project="fixture",
                    harness=dict(category="verify", inputs=PAIR, op="activate"),
                )
            with self.assertRaises(ValueError):
                service.dispatch(
                    "preview", remote=True, harness=dict(category="verify", inputs=PAIR)
                )
            row = await submit("verify", PAIR, project="fixture")
            self.assertEqual(row["scope"]["costs"]["upper_cc"], 0)
            with self.assertRaises(ValueError):
                await approve(dict(row, proof="wrong"))
            self.assertEqual(service.pending(), [])
            await approve(row)
            await service.service(once=True)
            rid = row["rid"]
            self.assertEqual((await result(rid, project="fixture"))["value"], 17)
            self.assertEqual(
                service.dispatch("replay", project="fixture", rid=rid)["new_cc"], 0
            )

    async def test_selection_explanation(self):
        with patch.object(db, "ROOT", self.d):
            row = service.dispatch(
                "preview", harness=dict(category="verify", inputs=dict(a="a", b=1))
            )
            self.assertEqual(row["state"], "ineligible")
            record = service.dispatch("explain", key=row["record"])
            self.assertEqual(record["context"]["selection"], row["selection"])
            db.put("project", "fixture", {"registered": True})
            with self.assertRaises(ValueError):
                service.dispatch(
                    "explain", remote=True, key=row["record"], project="fixture"
                )

    async def test_readers_fail_closed(self):
        from unittest.mock import Mock
        from uuid import uuid4

        from qtree_flow import Call, Refused, Worker, webos

        q = Mock()
        worker = Worker("cpu", processor="cpu")
        call = Call(str(uuid4()), "run", "root", 1, worker, 99, None, None, Mock())
        with patch.object(webos, "discover", return_value=[worker]):
            with self.assertRaises(Refused):
                webos.action(q).execute(call, dict(prompt="hello"))
            parent = dict(thread="t", turn="v", quote="old", prompt="a", answer="b")
            q.chat_cache.return_value = dict(parent, quote="new", model="cpu")
            with self.assertRaises(Refused):
                webos.action(q, parents={"cpu": parent}).execute(
                    call, dict(prompt="hello")
                )
        q.http_json.assert_not_called()
        call.save.assert_not_called()

    async def test_scope_changes(self):
        h = self.lab()
        ticket = h.preview("verify", PAIR)
        rid = ticket["rid"]
        h.approve(rid, ticket["proof"])
        h.action.version = "changed"
        row = await h.run(rid)
        self.assertEqual((row["state"], row["charged"]), ("paused", 0))
        self.assertIn("resources changed", row["reason"])

    async def test_cross_application(self):
        recipe = addition()
        recipe.update(
            id="blue",
            category="color",
            input=dict(
                type="object",
                additionalProperties=False,
                required=["color"],
                properties=dict(color="string"),
            ),
            when=dict(color="blue"),
            stages=[dict(template="transform", gates={"exact": "BLUE"})],
        )
        h = Harness(
            self.d,
            registry=Registry([recipe]),
            action=python_action(
                lambda task: task["inputs"]["color"].upper(), "blue-1"
            ),
        )
        row = h.preview("color", dict(color="blue"))
        h.approve(row["rid"], row["proof"])
        await h.run(row["rid"])
        self.assertEqual(h.result(row["rid"])["value"], "BLUE")

    def test_held_out_inputs(self):
        from qtree_harness.bench import dataset

        def requests(split):
            return {digest(c["inputs"]) for c in dataset(split)["cases"]}

        self.assertFalse(requests("development") & requests("qualification"))
