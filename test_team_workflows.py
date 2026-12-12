import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import team_engine
import team_evidence
import team_flow
import team_store as db
import team_workflows as service
from qtree_flow import Journal
from qtree_flow.audit import audit


class ProjectWorkflows(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        location = patch.object(db, "ROOT", Path(folder.name))
        location.start()
        self.addCleanup(location.stop)

    async def test_remote_boundary(self):
        with self.assertRaises(ValueError):
            service.dispatch("preview", registered="digits", remote=True)
        db.put("project", "test", {"registered": True})
        with self.assertRaises(ValueError):
            service.dispatch(
                "preview",
                project="test",
                definition=service.template("digits"),
                remote=True,
            )
        preview = service.dispatch(
            "preview", registered="approval", project="test", remote=True
        )
        rid = preview["rid"]
        self.assertEqual(service.pending(), [])
        service.dispatch(
            "approve", project="test", remote=True, rid=rid, proof=preview["proof"]
        )
        self.assertEqual(service.pending(), [rid])
        await service.service(once=True)
        review = service.dispatch("status", rid=rid, project="test")
        self.assertEqual(review["waiting"]["op"], "approve")
        service.dispatch("signal", rid=rid, project="test", key="review", value=True)
        await service.service(once=True)
        self.assertEqual(service.dispatch("status", rid=rid)["state"], "completed")
        self.assertTrue(service.dispatch("audit", rid=rid)["settled"])

    async def test_evidence_recovery(self):
        source = dict(base="a" * 40)
        for reply, expected in (
            ("[]", False),
            (json.dumps(dict(sources=["fact:1"], unresolved=[])), True),
        ):
            run = unittest.mock.Mock()
            run.s = dict(
                lead="local", snapshot=source, strict_evidence=True, question="What?"
            )
            run.w = {"answer": "untrusted"}
            run.brief = AsyncMock(side_effect=["[]", reply])
            with patch.object(
                team_evidence, "lines", return_value={"fact:1": "Verified."}
            ):
                await team_evidence.cite(run)
            self.assertEqual(run.brief.await_count, 2)
            self.assertIs(run.w["verified"], expected)
            if expected:
                self.assertEqual(run.w["answer"], "fact:1  Verified.")

    async def test_rate_only_investigation(self):
        for valid in (True, False):
            s = dict(
                home=db.HOME,
                question="check",
                checks=3,
                mode="read",
                helpers=[],
                workers={"cpu": {"slots": 1, "host": "reader"}},
                prices={"cpu": {"input": 1}},
                **team_flow.approval(3, "read", [], False, True),
            )
            row = db.create(s)
            db.approve(row["id"], row["proof"])
            r = team_engine.Run(db.read(row["id"]))

            async def prepare():
                r.w["prepared"] = ["cpu"]
                return ["cpu"]

            async def read(key, role, target, text):
                job = r.intent(key, kind="cpu", role=role, target=target, job=key)
                r.finish(job, answer="checked", cc=2)
                return "checked"

            async def review(roles, answers):
                self.assertEqual(len(answers), 3)
                r.w.update(answer="result", basis="test")
                r.save()

            async def accept():
                r.w.update(
                    verified=valid,
                    claims=[1] if valid else [],
                    unresolved=[] if valid else ["Missing evidence"],
                )
                r.save()

            r.context = AsyncMock(return_value=["parent", "turn"])
            r.preparation = prepare
            r.instructions = AsyncMock(
                return_value=(list(team_engine.ROLES), ["check"] * 3)
            )
            r.worker = read
            r.review = review
            r.accept = accept
            if valid:
                await team_flow.execute(r)
            else:
                with self.assertRaisesRegex(ValueError, "Evidence incomplete"):
                    await team_flow.execute(r)
            with Journal(service.directory()) as j:
                report = audit(j, r.w["workflow_id"])
                self.assertEqual((report["charged"], report["reserved"]), (6, 0))
                self.assertEqual(report["state"], "completed" if valid else "failed")


class OperatorCoverage(unittest.IsolatedAsyncioTestCase):
    async def test_installed_templates(self):
        from qtree_flow import Engine
        from qtree_flow.spec import OPS

        with tempfile.TemporaryDirectory() as d, Engine(d) as e:
            r = await e.execute(service.template("control-check"))
            rid = r["rid"]
            for key in ("continue", "accept"):
                self.assertEqual(r["reason"], "signal:" + key)
                e.control(rid, "signal", key=key, value=True)
                r = await e.run(rid)
            self.assertEqual(r["state"], "completed")
            self.assertEqual(r["result"]["value"], 17)
            ops = {n["op"] for n in e.inspect(rid)["nodes"]}
            cancelled = await e.execute(service.template("cancel-check"))
            self.assertEqual(cancelled["state"], "cancelled")
            ops.update(n["op"] for n in e.inspect(cancelled["rid"])["nodes"])
            self.assertEqual(ops, set(OPS))
