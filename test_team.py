import asyncio
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import team
import team_engine as e
import team_git as git
import team_mcp as mcp
import team_store as db

GPU = "qwen4-a-gpu"
CPU = "qwen4-a-cpu"
OTHER = "qwen4-b-cpu"
PRICES = {"resident": 1, "disk": 2, "ram": 1, "input": 3, "output": 4}
GROUPS = {
    t: {
        "jobs": True,
        "maintenance": False,
        "host": t.split("-")[1],
        "cc_per_1000": PRICES,
        "transfer": True,
    }
    for t in (GPU, CPU, OTHER)
}


class Teams(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        p = patch.object(db, "ROOT", Path(tmp.name))
        p.start()
        self.addCleanup(p.stop)
        self.thread, self.anchor = str(uuid4()), str(uuid4())

    async def fake(self, op, **d):
        if op == "groups":
            return GROUPS
        if op == "placement":
            return {"turn_id": self.anchor, "worker_group": GPU}
        if op == "quote-cpu":
            return {
                "turn": self.anchor,
                "model": d["target"],
                "saved_tokens": 100,
                "branch": {"hold_cc": 25},
            }
        raise AssertionError("Unexpected operation " + op)

    async def create(self, **kw):
        with patch.object(e, "api", side_effect=self.fake):
            return await e.preview("question", thread=self.thread, **kw)

    async def test_single_approval_and_cancel(self):
        row = await self.create()
        rid = row["id"]
        with self.assertRaises(ValueError):
            db.approve(rid, "wrong")
        self.assertEqual(db.read(rid)["state"], "preview")
        for _ in range(2):
            db.approve(rid, row["proof"])
        self.assertEqual(len(db.listing(True)), 1)
        db.cancel(rid)
        self.assertEqual(db.approve(rid, row["proof"])["state"], "cancelled")
        self.assertFalse(db.listing(True))

    async def test_previous_turn_and_no_second_copy(self):
        row = await self.create(warm=True)
        self.assertEqual(row["spec"]["workers"][OTHER]["copy_cc"], 0)
        self.assertEqual(row["spec"]["workers"][OTHER]["warm_cc"], 25)
        db.approve(row["id"], row["proof"])
        db.save(row["id"], row["work"], "completed")
        with patch.object(e, "api", side_effect=self.fake):
            r = await e.preview("again", previous=row["id"], copies=False)
            self.assertEqual(r["spec"]["anchor"], self.anchor)
            self.anchor = str(uuid4())
            with self.assertRaisesRegex(ValueError, "advanced"):
                await e.preview("again", previous=row["id"])
        with patch.object(e, "api") as api:
            await e.Run(r).prepare(OTHER, {"copy_cc": 0})
            api.assert_not_called()
        view = await team.ui(
            {"thread": self.thread, "action": {"op": "result", "args": row["id"]}}
        )
        self.assertIn(row["id"], view["options"][0]["action"]["draft"])

    async def test_receipt_recovery_no_resubmit(self):
        row = await self.create()
        run = e.Run(db.approve(row["id"], row["proof"]))
        job = run.intent(
            "extract",
            role="extract",
            kind="cpu",
            target=OTHER,
            job=str(uuid4()),
            parent=self.thread,
            anchor=self.anchor,
            saved=100,
        )
        receipt = {
            "job": job["job"],
            "target": OTHER,
            "kind": "cpu",
            "anchor": self.anchor,
            "charged_cc": 5,
            "turn": str(uuid4()),
            "status": "completed",
            "answer": "yes",
            "local_disk": 100,
            "evaluated": 5,
        }
        recovered = e.Run(db.read(row["id"]))
        with patch.object(e, "api", return_value=receipt) as api:
            for _ in range(2):
                self.assertEqual(
                    await recovered.worker("extract", "extract", OTHER, "question"),
                    "yes",
                )
            api.assert_awaited_once_with(
                "job-status", thread=self.thread, job=job["job"]
            )
        self.assertEqual(db.read(row["id"])["cc"], 5)
        for bad in [
            {"anchor": "stale"},
            {"local_disk": 1},
            {"job": "wrong"},
            {"charged_cc": -1},
        ]:
            with self.assertRaises(ValueError):
                e.verify(job, {**receipt, **bad})

    async def test_copy_once_and_recheck(self):
        row = await self.create()
        run = e.Run(db.approve(row["id"], row["proof"]))
        run.parent, run.anchor = self.thread, self.anchor
        entry = {"copy_cc": 23, "host": "b"}
        r = {
            "status": "quoted",
            "transfer_cc": 23,
            "source": GPU,
            "turn": self.anchor,
            "job": "j",
            "confirm": "q",
        }
        settled = {
            "status": "posted",
            "turn": self.anchor,
            "target": OTHER,
            "charged_cc": 23,
            "payload_bytes": 20,
        }
        with patch.object(e, "api", side_effect=[r, settled, settled]) as api:
            await run.prepare(OTHER, entry)
            await run.prepare(OTHER, entry)
            self.assertEqual(sum("confirm" in c.kwargs for c in api.await_args_list), 1)
        self.assertEqual(db.read(row["id"])["cc"], 23)

    async def test_disagreement_and_no_progress(self):
        row = await self.create()
        run = e.Run(db.approve(row["id"], row["proof"]))
        answers = ["yes", "no", "yes", "yes"]
        run.worker = AsyncMock(side_effect=answers)
        run.lead = AsyncMock(
            side_effect=["{}", '{"answer":"yes","basis":"insufficient","next":""}']
        )
        await run.investigate()
        self.assertEqual(run.worker.await_count, 4)
        self.assertIn("Conflicting", run.w["basis"])

    async def test_dynamic_rounds_stop_on_evidence(self):
        row = await self.create()
        run = e.Run(db.approve(row["id"], row["proof"]))
        run.worker = AsyncMock(side_effect=["one", "two", "three", "four", "five"])
        run.lead = AsyncMock(
            side_effect=[
                "{}",
                '{"answer":"a","next":"check 1"}',
                '{"answer":"b","next":"check 2"}',
                '{"answer":"c","basis":"four and five validated"}',
            ]
        )
        await run.investigate()
        self.assertEqual(run.w["answer"], "c")
        self.assertEqual(run.worker.await_count, 5)

    async def test_distinct_targets_parallel_siblings_serialize(self):
        run = e.Run(await self.create())
        active = set()
        overlap = []

        async def branch(name, role, target, *args):
            self.assertNotIn(target, active)
            active.add(target)
            overlap.append(len(active))
            await asyncio.sleep(0.01)
            active.remove(target)

        run.branch = branch
        await asyncio.gather(
            *(
                run.worker(str(i), "check", t, "?")
                for i, t in enumerate([CPU, CPU, OTHER])
            )
        )
        self.assertEqual(max(overlap), 2)

    async def test_cancel_before_billable_step(self):
        row = await self.create()
        run = e.Run(db.approve(row["id"], row["proof"]))
        run.save()
        db.cancel(row["id"])
        with self.assertRaises(e.Stop):
            run.intent("seed")
        with patch.object(e, "api") as api:
            await e.process(row["id"])
            api.assert_not_called()
        self.assertEqual(db.read(row["id"])["state"], "cancelled")

    async def test_server_checks_approval_and_home(self):
        row = await self.create()
        with self.assertRaises(ValueError):
            await team.local(
                {
                    "home": "elsewhere",
                    "op": "approve",
                    "data": {"rid": row["id"], "proof": row["proof"]},
                }
            )
        with self.assertRaises(ValueError):
            await mcp.call("qtree_result", {"run": row["id"]})
        with self.assertRaises(ValueError):
            await mcp.call("approve", {"run": row["id"]})
        with self.assertRaises(ValueError):
            await mcp.call("qtree_preview", {"brief": "x", "thread": self.thread})
        with self.assertRaises(ValueError):
            e.safe_text("ccapi_" + "x" * 70)
        self.assertNotIn("approve", {t["name"] for t in mcp.tools()})

    async def test_openai_only_receives_brief_and_findings(self):
        row = await self.create()
        run = e.Run(db.approve(row["id"], row["proof"]))
        run.s.update(lead="openai", excerpt="chosen", snapshot={"repo": "hidden"})
        with patch.object(e, "openai", return_value="answer") as model:
            await run.lead("plan", "review", ["finding"])
        prompt = model.await_args.args[0]
        self.assertIn("chosen", prompt)
        self.assertIn("finding", prompt)
        for hidden in ("hidden", self.thread, self.anchor, run.rid):
            self.assertNotIn(hidden, prompt)

    async def test_scoring_is_per_role(self):
        db.observe("run-1", "verify", {"target": OTHER, "role": "verify"}, "useful")
        self.assertEqual(e.rank([CPU, OTHER], "verify", set()), OTHER)
        self.assertEqual(e.rank([CPU, OTHER], "extract", set()), CPU)
        db.observe("run-1", "verify", {"target": OTHER, "role": "verify"}, "incorrect")
        self.assertEqual(e.rank([CPU, OTHER], "verify", set()), CPU)


@unittest.skipUnless(shutil.which("bwrap"), "requires bubblewrap")
class Delivery(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        self.repo = self.root / "src"
        self.repo.mkdir()
        git.git(self.repo, "init", "-b", "main")
        git.git(self.repo, "config", "user.email", "test@example.invalid")
        git.git(self.repo, "config", "user.name", "qtree tests")
        (self.repo / "number.py").write_text("N=1\n")
        git.git(self.repo, "add", "number.py")
        git.git(self.repo, "commit", "-m", "start")
        self.remote = self.root / "remote.git"
        git.git(self.root, "init", "--bare", "-b", "main", str(self.remote))
        git.git(self.repo, "remote", "add", "origin", str(self.remote))
        git.git(self.repo, "push", "origin", "main")
        self.s = git.snapshot(
            git.policy(
                self.repo,
                ["number.py"],
                [["python3", "-c", "from number import N; assert N==2"]],
                "origin",
                "main",
            ),
            "publish",
        )

    def test_verified_delivery(self):
        part = git.commit(self.s, "run-1", self.root / "part", "number.py", "N=2\n")
        merged = git.combine(self.s, "run-1", self.root / "combined", [part])
        git.publish(self.s, merged)
        self.assertEqual(git.git(self.remote, "rev-parse", "main"), merged)
        self.assertEqual(git.git(self.repo, "rev-parse", "HEAD"), self.s["base"])
        with self.assertRaises(ValueError):
            git.publish(self.s, merged)

    def test_wrong_file_failed_check_dirty_source(self):
        for name in ("outside", "number.py"):
            with self.assertRaises(ValueError):
                git.commit(self.s, "run-2", self.root / "part", name, "N=3\n")
        (self.repo / "dirty").write_text("uncommitted")
        with self.assertRaises(ValueError):
            git.validate(self.s, "edit")
        self.assertEqual(git.git(self.remote, "rev-parse", "main"), self.s["base"])
