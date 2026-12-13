"""Offline exercises of home, queue, gate, lost receipt and independent verification."""

import io
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import team
import team_engine as engine
import team_evidence as evidence
import team_exchange as exchange
import team_gate as gate
import team_git as git
import team_queue as queue
import team_store as db

RID = "run-" + "a" * 20
GPU = "qwen4-test-gpu"


class Temp(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.root = Path(temp.name)
        change = patch.object(db, "ROOT", self.root)
        change.start()
        self.addCleanup(change.stop)


class Queue(Temp):
    def setUp(self):
        super().setUp()
        s = {
            "paths": ["item.py"],
            "parts": {},
            "checks": [["true"]],
            "writers": ["a", "b"],
            "base": "b" * 40,
            "exchange": "ssh://git/demo.git",
        }
        self.profile = queue.profile("demo", s)
        self.row = db.create(
            {
                "snapshot": s,
                "home": db.HOME,
                "question": "fix",
                "project": "demo",
                "gpu": GPU,
                "prices": {GPU: {"input": 1}},
                "lead": "local",
            },
            RID,
        )
        self.run = engine.Run(db.approve(RID, self.row["proof"]))
        self.run.save()
        queue.offer(self.run)
        self.receipt = {
            "job": str(uuid4()),
            "turn": str(uuid4()),
            "state": "done",
            "target": GPU,
            "answer": '{"old":"a","new":"b"}',
            "cc": 5,
        }

    def claim(self, writer):
        return queue.rpc("pull", writer, "demo", consent=db.digest(self.profile))

    def update_task(self, op, writer, task, **kw):
        return queue.rpc(
            op, writer, "demo", rid=RID, part=task["part"], lease=task["lease"], **kw
        )

    def expire(self):
        with db.database() as con:
            con.execute("UPDATE tasks SET until=0")

    def test_lease_reassignment_and_paid_fence(self):
        self.assertIsNone(self.claim("intruder"))
        self.assertIsNone(queue.rpc("pull", "a", "demo", consent="old"))
        first = self.claim("a")
        self.assertIsNone(self.claim("b"))
        self.expire()
        second = self.claim("b")
        with self.assertRaises(ValueError):
            self.update_task("start", "a", first)
        self.update_task("start", "b", second)
        self.expire()
        self.assertIsNone(self.claim("a"))
        recovered = self.claim("b")
        with self.assertRaises(ValueError):
            self.update_task(
                "proposal", "b", recovered, receipt=dict(self.receipt, cc=-1)
            )
        self.update_task("proposal", "b", recovered, receipt=self.receipt)
        self.expire()
        final = self.claim("a")
        self.assertEqual(final["receipt"]["job"], self.receipt["job"])
        with self.assertRaises(ValueError):
            self.update_task("start", "a", final)
        for _ in range(2):
            self.update_task("return", "a", final, sha="c" * 40)
            exchange.progress(self.run, queue.offer(self.run))
        self.assertEqual(db.read(RID)["cc"], 5)
        self.assertIsNone(self.claim("a"))

    def test_cancellation_fences_late_result(self):
        task = self.claim("a")
        self.update_task("start", "a", task)
        db.cancel(RID)
        self.assertEqual(self.update_task("heartbeat", "a", task), "stop")
        self.assertEqual(
            self.update_task("proposal", "a", task, receipt=self.receipt), "stop"
        )
        with self.assertRaises(ValueError):
            self.update_task("return", "a", task, sha="b" * 40)
        self.expire()
        self.assertIsNone(self.claim("b"))

    def test_uncertain_never_repaid(self):
        t = self.claim("a")
        self.update_task("start", "a", t)
        self.update_task("return", "a", t, error="no receipt")
        self.expire()
        self.assertIsNone(self.claim("a"))
        self.assertEqual(queue.records(RID)[0]["state"], "uncertain")


class Verification(Temp):
    def test_gate_rejects_shell_traversal_main_rewrite_and_deletion(self):
        for cmd in [
            "bash",
            "qtree-v1",
            "git-upload-pack /../other.git",
            "git-upload-pack /x.git; id",
            "git-receive-pack /x.git extra",
        ]:
            with self.subTest(cmd=cmd), self.assertRaises(ValueError):
                gate.git_request(cmd)
        ref = f"refs/heads/task/{RID}/part-2"
        for old, new, name in [
            ("a", "b", ref),
            ("0", "b", "refs/heads/main"),
            ("a", "0", ref),
        ]:
            with self.assertRaises(ValueError):
                gate.pre_receive(io.StringIO(f"{old * 40} {new * 40} {name}\n"))

    def test_quote_validation(self):
        with patch.object(git, "files", return_value={"file": "one\ntwo"}):
            rows, gaps = evidence.verify(
                {"base": "xyz"}, {"sources": ["file:2"], "unresolved": []}
            )
            self.assertEqual((rows[0]["quote"], gaps), ("two", []))
            for selection in (
                {"sources": ["file:3"], "unresolved": []},
                {"sources": [], "unresolved": []},
                {"sources": ["file:1"], "unresolved": [], "extra": "false"},
            ):
                with self.assertRaises(ValueError):
                    evidence.verify({"base": "xyz"}, selection)

    def test_unauthorized_patch(self):
        for text in (
            '{"old":"one","new":"two"}',
            '{"old":"other","new":"two"}',
            '{"old":"one","new":"x","path":"y"}',
        ):
            with self.assertRaises(ValueError):
                exchange.replacement(text, "one one")


class Interface(unittest.IsolatedAsyncioTestCase):
    async def test_native_mode_stays_edit_on_requote(self):
        with (
            patch.object(db, "get", return_value="demo"),
            patch.object(team, "preview", new_callable=AsyncMock) as preview,
        ):
            preview.side_effect = ValueError("stopped before api")
            with self.assertRaisesRegex(ValueError, "before api"):
                await team.ui(
                    {
                        "thread": "session",
                        "action": {
                            "op": "fanout",
                            "args": "--lab --edit --on host fix this",
                        },
                    }
                )
            self.assertEqual(preview.await_args.kwargs["mode"], "edit")
            self.assertEqual(preview.await_args.kwargs["workers"], ["qwen4-host-cpu"])

    async def test_direct_result_on_new_client(self):
        with (
            patch.object(db, "get", return_value=None),
            patch.object(db, "read", side_effect=ValueError),
            patch.object(db, "all_items", return_value={"demo": "home"}),
            patch.object(team, "request", return_value=True),
            patch.object(db, "put") as save,
        ):
            self.assertEqual(await team.locate(RID), "home")
            save.assert_called_once_with("route", RID, "home")

    async def test_five_groups(self):
        with tempfile.TemporaryDirectory() as tmp, patch.object(db, "ROOT", Path(tmp)):
            groups = {
                name: {
                    "host": name,
                    "jobs": True,
                    "maintenance": False,
                    "cc_per_1000": {"input": 5},
                    "slots": 1,
                    "transfer": True,
                }
                for name in [GPU] + [f"qwen4-{i}-cpu" for i in range(5)]
            }
            with patch.object(engine, "api", return_value=groups):
                spec = (await engine.preview("what", gpu=GPU))["spec"]
                self.assertEqual(spec["checks"], 5)
                with self.assertRaises(ValueError):
                    await engine.preview("what", gpu=GPU, checks=6)


class Relocation(Temp):
    def setUp(self):
        super().setUp()
        self.project = "example"
        self.src = self.root / "source"
        self.dst = self.root / "lessons" / "new"
        self.handoff = self.root / "export"
        self.src.mkdir()
        git.git(self.src, "init", "-b", "main")
        git.git(self.src, "config", "user.name", "qtree fixture")
        git.git(self.src, "config", "user.email", "test@example.invalid")
        (self.src / "records").write_text("evidence")
        git.git(self.src, "add", "records")
        git.git(self.src, "commit", "-m", "base")
        db.put(
            "project", self.project, git.policy(self.src, ["records"], [], None, None)
        )
        self.spec = {
            "home": db.HOME,
            "project": self.project,
            "mode": "read",
            "lead": "local",
        }

    def test_portable_history_and_frozen_approval(self):
        import team_move

        row = db.create(self.spec)
        db.approve(row["id"], row["proof"])
        with self.assertRaisesRegex(ValueError, "settle"):
            team_move.pack(self.project, self.handoff)
        work = {"answer": "evidence", "steps": {"review": {"cc": 10}}}
        db.save(row["id"], work, "completed")
        pending = db.create(self.spec)
        data = team_move.pack(self.project, self.handoff)
        with self.assertRaisesRegex(ValueError, "frozen"):
            db.approve(pending["id"], pending["proof"])
        self.assertEqual(db.read(pending["id"])["state"], "cancelled")
        with (
            patch.object(db, "ROOT", self.root / "other"),
            patch.object(db, "HOME", "other"),
        ):
            with self.assertRaisesRegex(ValueError, "digest"):
                team_move.restore(self.project, self.handoff, self.dst, "wrong")
            self.assertFalse(self.dst.exists())
            result = team_move.restore(
                self.project, self.handoff, self.dst, data["digest"]
            )
            self.assertEqual(result["base"], data["base"])
            self.assertEqual((self.dst / "records").read_text(), "evidence")
            self.assertTrue(db.read(row["id"])["archived"])
            self.assertEqual(db.read(row["id"])["cc"], 10)
            self.assertEqual(len(db.listing(project=self.project)), 2)
            self.assertFalse(db.listing(True))
            self.assertFalse(team_move.command("activate", self.project)["frozen"])
            with self.assertRaises(ValueError):
                db.approve(row["id"], row["proof"])
        self.assertTrue(team_move.inspect(self.project)["frozen"])

    def test_rejects_corrupt_bundle_and_dirty_sources(self):
        import team_move

        file = self.src / "records"
        file.write_text("modified")
        with self.assertRaises(ValueError):
            team_move.pack(self.project, self.handoff)
        file.write_text("evidence")
        data = team_move.pack(self.project, self.handoff)
        (self.handoff / "history.bundle").write_text("not a bundle")
        with (
            patch.object(db, "ROOT", self.root / "other"),
            self.assertRaisesRegex(ValueError, "bundle changed"),
        ):
            team_move.restore(self.project, self.handoff, self.dst, data["digest"])
        self.assertFalse(self.dst.exists())


class Audit(Temp):
    def test_exchange_needs_current_hook(self):
        import shutil

        path = self.root / "git/qtree/demo.git"
        (path / "hooks").mkdir(parents=True)
        (path / "qtree-enabled").touch()
        with patch.object(Path, "home", return_value=self.root):
            with self.assertRaises(ValueError):
                gate.git_request("git-receive-pack '/demo.git'")
            shutil.copy2(gate.__file__, path / "hooks/pre-receive")
            (path / "hooks/pre-receive").chmod(0o700)
            cmd = gate.git_request("git-receive-pack '/demo.git'")
            self.assertEqual(cmd[-2:], ["receive-pack", str(path)])
            (path / "hooks/pre-receive").write_text("exit 0")
            with self.assertRaises(ValueError):
                gate.git_request("git-receive-pack '/demo.git'")

    def test_wrong_proposal_and_file_rejected_on_home(self):
        repo = self.root / "app"
        repo.mkdir()
        git.git(repo, "init", "-b", "main")
        git.git(repo, "config", "user.name", "test")
        git.git(repo, "config", "user.email", "test@example.invalid")
        (repo / "a").write_text("hello")
        (repo / "b").write_text("text")
        git.git(repo, "add", "a", "b")
        git.git(repo, "commit", "-m", "fixture")
        base = git.git(repo, "rev-parse", "HEAD")
        task = {
            "rid": RID,
            "part": "part-0",
            "path": "a",
            "profile": {
                "base": base,
                "paths": ["a"],
                "checks": [["true"]],
                "parts": {},
                "exchange": "unused",
            },
        }
        for name in ("a", "b"):
            git.git(repo, "switch", "--detach", base)
            (repo / name).write_text("wrong")
            git.git(repo, "commit", "-am", "wrong")
            sha = git.git(repo, "rev-parse", "HEAD")
            with (
                patch.object(exchange, "transport"),
                patch.object(exchange, "current", return_value=sha),
                self.assertRaises(ValueError),
            ):
                exchange.verify_at_home(
                    task, repo, sha, {"answer": '{"old":"hello","new":"ok"}'}
                )


class Capacity(Temp):
    def test_one_gpu_token_for_two_writers(self):
        s = {
            "paths": ["a", "b"],
            "parts": {},
            "checks": [["true"]],
            "writers": ["one", "two"],
            "base": "b" * 40,
            "exchange": "git",
        }
        row = db.create(
            {
                "home": db.HOME,
                "project": "demo",
                "snapshot": s,
                "gpu": GPU,
                "prices": {GPU: {}},
                "question": "fix",
                "lead": "local",
            },
            RID,
        )
        run = engine.Run(db.approve(RID, row["proof"]))
        run.save()
        queue.offer(run)
        consent = db.digest(queue.profile("demo", s))
        a, b = [
            queue.rpc("pull", writer, "demo", consent=consent)
            for writer in s["writers"]
        ]

        def start(writer, task):
            return queue.rpc(
                "start", writer, "demo", rid=RID, part=task["part"], lease=task["lease"]
            )

        self.assertEqual(start("one", a), "writing")
        self.assertEqual(start("two", b), "busy")
        queue.rpc(
            "proposal",
            "one",
            "demo",
            rid=RID,
            part=a["part"],
            lease=a["lease"],
            receipt={
                "job": str(uuid4()),
                "turn": str(uuid4()),
                "state": "done",
                "answer": "{}",
                "target": GPU,
                "cc": 17,
            },
        )
        self.assertEqual(start("two", b), "writing")
        self.assertEqual(db.read(RID)["cc"], 17)

    def test_only_one_retry_of_confirmed_empty_turn(self):
        import asyncio

        import team_writer

        row = db.create({"home": db.HOME, "mode": "assignment", "lead": "local"})
        rid = row["id"]
        db.approve(rid, row["proof"])
        work = {
            "steps": {
                "independent": {
                    "state": "submitted",
                    "job": str(uuid4()),
                    "turn": str(uuid4()),
                    "target": GPU,
                }
            },
            "error": "failed, last status: 429",
        }
        db.save(rid, work, "paused")
        good = {
            "requests": 1,
            "pending": 0,
            "workers": [GPU],
            "cc": 0,
            "completed": 0,
            "evaluated": 0,
            "resident": 0,
            "accepted": 0,
            "host_ram": 0,
            "local_disk": 0,
        }
        for item in ("cc", "evaluated", "completed", "pending", "accepted"):
            with (
                patch.object(
                    team_writer.fleet, "receipt", return_value={**good, item: 1}
                ),
                self.assertRaises(ValueError),
            ):
                asyncio.run(team_writer.retry_empty(db.read(rid)))
        with patch.object(team_writer.fleet, "receipt", return_value=good):
            asyncio.run(team_writer.retry_empty(db.read(rid)))
        retry = db.read(rid)
        self.assertEqual(retry["state"], "preview")
        self.assertEqual(retry["work"]["rejections"], [good])
        db.approve(rid, row["proof"])
        db.save(rid, {**work, "rejections": [good]}, "paused")
        with self.assertRaises(ValueError):
            asyncio.run(team_writer.retry_empty(db.read(rid)))


class Health(Temp):
    def test_ssh_probe_does_not_consume_calling_script(self):
        import json
        import subprocess

        import team_access as access

        (self.root / "peers.json").write_text(json.dumps({"hosts": ["example"]}))
        result = subprocess.CompletedProcess([], 0, "example\n", "")
        with (
            patch.object(access, "BASE", self.root),
            patch.object(access.sys, "argv", ["access", "health"]),
            patch.object(access.socket, "gethostname", return_value="local"),
            patch.object(subprocess, "run", return_value=result) as probe,
            patch("builtins.print"),
        ):
            access.main()
            self.assertEqual(probe.call_args.kwargs["stdin"], subprocess.DEVNULL)


class Enrollment(Temp):
    def test_pin_alias_and_reject_ambiguous_destinations(self):
        import team_access as access

        hosts = ["desk", "work", "git"]
        self.assertEqual(
            access.hostnames(hosts, ["work=system-host"]),
            {"desk": "desk", "work": "system-host", "git": "git"},
        )
        for pins in (
            ["unknown=work"],
            ["work=not a name"],
            ["work=desk"],
            ["desk=work", "work=desk"],
            ["work=a", "work=b"],
            ["work=a", "desk=a"],
        ):
            with self.subTest(pins=pins), self.assertRaises(ValueError):
                access.hostnames(hosts, pins)

    def test_enrolled_alias_health_and_destination_pin(self):
        import json
        import subprocess

        import team_access as access

        peers = self.root / "peers.json"
        info = {"host": "work", "hosts": ["work", "git"]}
        peers.write_text(json.dumps(info))
        with (
            patch.object(access, "BASE", self.root),
            patch.object(access.socket, "gethostname", return_value="system-host"),
            patch.object(access.sys, "argv", ["access", "health"]),
            patch.object(
                subprocess,
                "run",
                return_value=subprocess.CompletedProcess([], 0, "git\n", ""),
            ) as probe,
            patch("builtins.print"),
        ):
            self.assertEqual(access.local_name(), "system-host")
            peers.write_text(json.dumps(dict(info, hostname="system-host")))
            self.assertEqual(access.local_name(), "work")
            access.main()
            probe.assert_called_once()
            self.assertEqual(probe.call_args.args[0][-2:], ["git", "qtree-health-v1"])
            self.assertEqual(probe.call_args.kwargs["stdin"], subprocess.DEVNULL)
            peers.write_text(json.dumps(dict(info, hostname="unexpected")))
            with self.assertRaisesRegex(ValueError, "identity changed"):
                access.local_name()

    def test_wrong_install_target_rejected_before_writes(self):
        import team_access as access

        payload = {"target": "work", "inventory": {"work": {"hostname": "expected"}}}
        with (
            patch.object(access, "BASE", self.root),
            patch.object(access.socket, "gethostname", return_value="other"),
            patch.object(access.os, "umask"),
            self.assertRaisesRegex(ValueError, "Wrong enrollment destination"),
        ):
            access.install(payload)
        self.assertEqual(list(self.root.iterdir()), [])
