"""Local, unmetered exercises of the same graph the home executes."""

import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import team_store as db
import team_workflows as api
from qtree_code import flow, service, ui, work
from qtree_flow import Action, Engine, Output, Worker
from team_git import git


def check(code):
    return ["python3", "-c", code]


class Assembly(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        store = patch.object(db, "ROOT", root / "home")
        store.start()
        self.addCleanup(store.stop)
        self.directory = api.directory()
        self.repos = {}
        for k, fmt in [("lib", "sha256"), ("app", "sha1")]:
            repo = root / k
            repo.mkdir()
            self.repos[k] = repo
            git(repo, "init", "--object-format=" + fmt, "-b", "main")
            git(repo, "config", "user.name", "Fixture")
            git(repo, "config", "user.email", "example@example.invalid")
            (repo / "value.py").write_text("n = 0\n")
            (repo / "hidden.py").write_text("PRIVATE = 'hidden sentinel'\n")
            git(repo, "add", ".")
            git(repo, "commit", "-m", "Start")
            db.put("project", k, dict(repo=str(repo), remote=None))
        self.member = dict(
            read=["value.py"],
            checks=[check("import value")],
            build_for={"lib": ["value.py"]},
        )
        self.a = dict(
            name="feature",
            members={"lib": "lib", "app": "app"},
            parts=[
                dict(
                    id="consumer",
                    repo="app",
                    path="value.py",
                    goal="Consumer",
                    needs=["provider"],
                    checks=[check("import value;assert value.n==3")],
                ),
                dict(
                    id="provider",
                    repo="lib",
                    path="value.py",
                    goal="Provider",
                    checks=[check("import value;assert value.n==2")],
                ),
            ],
            checks=[
                check(
                    "from lib.value import n; import app.value;assert app.value.n==n+1"
                )
            ],
        )
        self.conf = dict(
            read=["value.py"], checks=[check("import value")], assembly=self.a
        )
        work.register("app", self.member)
        work.register("lib", self.conf)
        self.calls = []
        self.bad = False

        def send(call, data):
            p = data["prompt"]
            self.calls.append(p)
            return json.dumps(
                dict(
                    content="n = "
                    + ("1" if self.bad else "2" if "Assignment provider" in p else "3")
                    + "\n"
                )
            )

        self.backend = (
            [Worker("gpu", capabilities=("webos",))],
            Action(send, "webos", repeatable=True),
        )

    def plan(self, **params):
        return flow.plan(
            self.directory,
            "lib",
            dict(kind="build", brief="Build value", **params),
            backend=self.backend,
        )

    def execute(self, row, approve=True):
        rid = row["rid"]
        if approve:
            api.dispatch("approve", project="lib", rid=rid, proof=row["proof"])
        with Engine(
            self.directory, **flow.config(row["scope"]["context"], self.backend)
        ) as e:
            asyncio.run(e.run(rid))
        return api.dispatch("status", project="lib", rid=rid)

    def clean(self):
        for repo in self.repos.values():
            self.assertFalse(git(repo, "for-each-ref", "refs/heads/task"))
            self.assertFalse(git(repo, "status", "--porcelain"))

    def test_delivery(self):
        row = self.plan(serial=True)
        self.assertFalse(self.calls)
        preview = api.dispatch("status", project="lib", rid=row["rid"])
        self.assertIn("after provider", api.ui_text(preview))
        r = self.execute(row)
        self.assertEqual(r["state"], "completed", str(r["result"])[:380])
        self.assertEqual(len(self.calls), 2)
        self.assertIn("+n = 2", self.calls[1])
        self.assertNotIn("hidden sentinel", str(self.calls))
        self.assertIn("verified together", ui.completed(r)["body"])
        for k, d in r["code"]["result"]["repositories"].items():
            repo = self.repos[k]
            self.assertEqual(git(repo, "rev-parse", d["branch"]), d["commit"])
            self.assertEqual(git(repo, "rev-parse", "HEAD"), d["base"])
            changes = service.map_query(
                self.directory, "lib", r["rid"], dict(kind="changes", member=k)
            )
            self.assertEqual(changes["revision"], d["commit"])
        self.assertEqual(
            api.dispatch("replay", rid=r["rid"], project="lib")["new_cc"], 0
        )
        self.execute(row, False)
        self.assertEqual(len(self.calls), 2)

    def test_prerequisite_blocks_consumer(self):
        self.bad = True
        r = self.execute(self.plan())
        self.assertEqual(r["state"], "failed")
        self.assertEqual(len(self.calls), 2)
        self.assertTrue(all("Assignment provider" in p for p in self.calls))
        self.clean()

    def test_incompatible(self):
        self.a["checks"] = [check("raise AssertionError")]
        work.register("lib", self.conf)
        r = self.execute(self.plan())
        self.assertEqual(r["state"], "failed")
        self.assertIn("Combined integration failed", api.ui_text(r))
        self.clean()

    def test_resume_partial_delivery(self):
        row = self.plan()

        def interrupt(path, *args, **kw):
            if args[0] == "update-ref" and Path(path) == self.repos["lib"]:
                raise OSError("simulated interruption")
            return git(path, *args, **kw)

        with patch("qtree_code.assembly.git", interrupt):
            r = self.execute(row)
        self.assertEqual(r["state"], "paused", r["reason"])
        self.assertTrue(git(self.repos["app"], "for-each-ref", "refs/heads/task"))
        api.dispatch("resume", rid=r["rid"], project="lib")
        r = self.execute(row, False)
        self.assertEqual(r["state"], "completed", r["reason"])
        self.assertEqual(len(self.calls), 2)

    def test_member_consent_budget_and_stale_preview(self):
        import team_move

        row = self.plan()
        git(self.repos["app"], "commit", "--allow-empty", "-m", "Change base")
        with self.assertRaises(ValueError):
            self.execute(row)
        work.register("app", dict(self.member, build_for={}))
        with self.assertRaises(ValueError):
            self.plan()
        work.register("app", dict(self.member, max_cc=12))
        with self.assertRaises(ValueError):
            self.plan(max_cc=13)
        row = self.plan()
        api.dispatch("approve", project="lib", rid=row["rid"], proof=row["proof"])
        self.assertIn(row["rid"], team_move.inspect("app")["blockers"])
        self.assertFalse(self.calls)

    def test_duplicate_cyclic_unsafe_and_scope(self):
        consumer, provider = self.a["parts"]
        for parts in (
            [consumer, provider, provider],
            [consumer, dict(provider, needs=["consumer"])],
            [consumer, dict(provider, path="../bad")],
            [consumer, dict(provider, checks=[])],
        ):
            with self.assertRaises(ValueError):
                work.register(
                    "lib", dict(self.conf, assembly=dict(self.a, parts=parts))
                )
        with self.assertRaises(ValueError):
            self.plan(part="value.py")
        row = self.plan()
        db.put("frozen", "app", True)
        with self.assertRaises(ValueError):
            self.execute(row)
        self.clean()

    def test_out_of_scope_edit_and_preexisting_ref(self):
        def invalid(call, d):
            return json.dumps(dict(path="hidden.py", content="n = 2"))

        original = self.backend
        self.backend = (original[0], Action(invalid, "webos", repeatable=True))
        self.assertEqual(self.execute(self.plan())["state"], "failed")
        self.clean()
        self.backend = original
        row = self.plan()
        branch = "task/" + row["rid"] + "/tested"
        repo = self.repos["lib"]
        git(repo, "branch", branch)
        self.assertEqual(self.execute(row)["state"], "failed")
        self.assertEqual(git(repo, "rev-parse", branch), git(repo, "rev-parse", "HEAD"))
        self.assertFalse(git(self.repos["app"], "for-each-ref", "refs/heads/task"))

    def test_budget_stop_and_cancel(self):
        self.backend = (
            self.backend[0],
            Action(
                lambda c, d: Output(
                    json.dumps(dict(content="n = 2\n")), receipt=dict(id=c.id, cc=8)
                ),
                "webos",
                lambda w, d: 8,
                bounded=True,
            ),
        )
        row = self.plan(max_cc=8)
        status = self.execute(row)
        self.assertEqual(status["state"], "failed")
        self.assertEqual((status["charged"], status["reserved"]), (8, 0))
        row = self.plan()
        status = api.dispatch("cancel", project="lib", rid=row["rid"])
        self.assertEqual(status["state"], "cancelled")
        self.clean()

    def test_accept_multiple_changes_and_retry_only_rejected_part(self):
        count = []

        def send(call, d):
            p = d["prompt"]
            count.append(p)
            if len(count) == 1:
                return '{"edits":[{"old":"n = 0","new":"n = 1"},{"old":"= 1","new":"= 2"}]}'
            if len(count) == 2:
                return '{"content":"n = 4"}'
            self.assertIn("Rejected diff", p)
            return '{"content":"n = 3"}'

        self.backend = (self.backend[0], Action(send, "webos", repeatable=True))
        r = self.execute(self.plan())
        self.assertEqual(r["state"], "completed")
        self.assertEqual(len(count), 3)
        self.assertIn("Assignment consumer", count[-1])
        self.assertEqual(len(r["code"]["rejections"]), 1)
        with self.assertRaises(ValueError):
            service.map_query(
                self.directory, "lib", r["rid"], dict(kind="changes", member="private")
            )

    def test_combined_proof(self):
        from qtree_code import assembly

        row = self.plan()
        r = self.execute(row)
        result = r["code"]["result"]
        result["repositories"]["app"]["commit"] = "f" * 40
        with self.assertRaises(ValueError):
            assembly.verify(row["scope"]["context"], row["rid"], result)
