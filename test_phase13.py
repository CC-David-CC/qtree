"""Offline qualification. The optional replay uses only a local Git object and bwrap."""

import asyncio
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import team_store as db
from benchmarks.phase13 import fixture as f
from benchmarks.phase13 import flow, tasks
from qtree_flow import Action, Worker
from qtree_flow.audit import audit
from team_git import git

FILE = "team_access.py"
CHOICE = dict(
    path=FILE,
    function="main",
    command=f.COMMAND,
    sample="hello\n",
    hypotheses=["one", "two"],
)
PLAN = dict(
    cause="test hypothesis",
    alternative="different explanation",
    evidence_line=160,
    change="isolated change",
    dependencies=[],
)
FIX = dict(
    first=161,
    last=161,
    replacement="                    stdin=subprocess.DEVNULL, check=False,",
)


class Protocol(unittest.TestCase):
    def test_assignments(self):
        self.assertEqual(flow.LEVELS, (4, 3, 2))
        for level in flow.LEVELS:
            brief = tasks.investigation(level, "anonymous search results")
            self.assertEqual("Failing behavioral test" in brief, level < 4)
            self.assertEqual(FILE in brief, level == 2)
            for hint in (
                "stdin",
                "ssh",
                "DEVNULL",
                "161",
                "offline",
                "qtree-health-v1",
                "probe.py",
            ):
                self.assertNotIn(hint, brief)
        self.assertNotIn(f.COMMAND, tasks.brief(4))

    def test_constrained_scope(self):
        symbol = dict(
            path="other.py", name="main", kind="function", test=False, line=1, end=2
        )
        m = dict(symbols=[symbol])
        result = dict(CHOICE, path="other.py")
        # Allow the worker to pick the wrong function. Never use an answer key at Levels 3 and 4.
        self.assertEqual(tasks.select(m, 4, result), (symbol, "hello\n"))
        self.assertEqual(tasks.select(m, 3, result), (symbol, f.SAMPLE))
        with self.assertRaises(ValueError):
            tasks.select(m, 2, result)
        for extra in [
            dict(path="../outside"),
            dict(command="qtree access health && true"),
            dict(sample="\0"),
            dict(sample="X" * 129),
            dict(override=True),
            dict(hypotheses=["same", "Same"]),
        ]:
            with self.assertRaises(ValueError):
                tasks.select(m, 4, result | extra)

    def test_strict_and_local_edits(self):
        text = "def x():\n    return 1\n\ndef y():\n    return 2\n"
        s = dict(name="x", line=1, end=2)
        edit = dict(first=2, last=2, replacement="    return 3")
        self.assertIn("return 3", tasks.edit(text, s, edit))
        for extra in [
            dict(first=True),
            dict(last=3),
            dict(first=1),
            dict(command="echo 1"),
            dict(replacement="    return 3\nprint(0)"),
            dict(replacement="    return 1"),
        ]:
            with self.assertRaises(ValueError):
                tasks.edit(text, s, edit | extra)
        with self.assertRaises(ValueError):
            tasks.decode('{"line":1,"line":2}')

    def test_behavioral_evidence(self):
        result = dict(
            input_preserved=False,
            behavior_preserved=True,
            expected_bytes=1,
            remaining_bytes=0,
        )
        self.assertTrue(f.red([result]))
        self.assertFalse(f.green([result]))
        self.assertFalse(f.red([dict(result, behavior_preserved=False)]))
        self.assertFalse(
            f.green([dict(result, input_preserved=True, behavior_preserved=False)])
        )
        self.assertFalse(f.red([]))
        self.assertFalse(f.green([]))


@unittest.skipUnless(
    os.environ.get("QTREE_PHASE13_FIXTURE"),
    "set QTREE_PHASE13_FIXTURE to a local repo with the historical commit",
)
class Replay(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        folder = Path(tmp.name)
        root = patch.object(db, "ROOT", folder)
        root.start()
        self.addCleanup(root.stop)
        self.repo = folder / "trial"
        f.isolate(Path(os.environ["QTREE_PHASE13_FIXTURE"]), self.repo)
        self.trial = flow.Trial(self.repo, 4)
        self.assertEqual(git(self.repo, "rev-list", "--all", "--count"), "1")
        self.assertFalse(git(self.repo, "remote"))

    def execute(self, replies):
        prompts = []

        def fake(call, packet):
            prompts.append(packet["prompt"])
            result = replies[len(prompts) - 1]
            return result if isinstance(result, str) else json.dumps(result)

        with self.trial.engine(
            db.ROOT / "journal",
            Worker("fixture", capabilities=("webos",)),
            Action(fake, "webos", repeatable=True),
            "test",
        ) as engine:
            row = asyncio.run(engine.execute(flow.definition()))
            self.assertEqual(row["state"], "completed", row.get("reason"))
            self.assertEqual(audit(engine.j, row["rid"])["charged"], 0)
            self.assertEqual(asyncio.run(engine.run(row["rid"]))["state"], "completed")
            self.assertEqual(len(prompts), len(replies))
            self.assertNotIn("Failing behavioral test", prompts[0])
            for p in prompts:
                for hint in (
                    "DEVNULL",
                    "probe.py",
                    "normal_rpc",
                    "offline",
                    "branch:",
                    "qtree-health-replay",
                ):
                    self.assertNotIn(hint, p)
            return row["result"]["value"]

    def test_success_replay_and_bounded_retry(self):
        result = self.execute(["bad", CHOICE, PLAN, FIX])
        self.assertEqual(result["status"], "verified")
        self.assertEqual(result["suite"]["tests"], 69)
        self.assertEqual(git(self.repo, "rev-parse", f.BRANCH), result["commit"])
        self.assertEqual(git(self.repo, "rev-parse", "HEAD"), f.BASE)
        f.deliver(self.repo, result["commit"])
        with self.assertRaises(ValueError):
            f.deliver(self.repo, f.BASE)

    def test_invalid_stops(self):
        result = self.execute(["bad", "still bad"])
        self.assertEqual(result["status"], "invalid")
        self.assertFalse(git(self.repo, "for-each-ref", f.BRANCH))

    def test_no_skipping_peers_or_ignoring_failure(self):
        files = self.trial.files
        for before, after in [
            ("if socket.gethostname() != host:", "if False:"),
            ("if r.returncode or r.stdout.strip() != host:", "if False:"),
        ]:
            changed = (
                files[FILE]
                .replace(before, after)
                .replace(
                    'ssh(host, "qtree-health-v1"),',
                    'ssh(host, "qtree-health-v1"), stdin=subprocess.DEVNULL,',
                )
            )
            self.assertFalse(f.green(f.probe(files | {FILE: changed}, "hidden")))
        self.assertFalse(git(self.repo, "for-each-ref", f.BRANCH))

    def test_visible_success_hidden_failure(self):
        # Fix the one-host demonstration only.
        result = self.execute(
            [
                CHOICE,
                PLAN,
                dict(
                    FIX,
                    replacement='                    stdin=subprocess.DEVNULL if host=="example" else None, check=False,',
                ),
            ]
        )
        self.assertEqual(result["status"], "rejected")
        self.assertTrue(f.green(result["visible"]))
        self.assertFalse(git(self.repo, "for-each-ref", f.BRANCH))

    def test_auditor_veto(self):
        result = self.execute(
            [
                CHOICE,
                PLAN,
                dict(
                    FIX,
                    replacement='                    stdin=subprocess.DEVNULL if host in ("example","spare") else None, check=False,',
                ),
            ]
        )
        self.assertEqual(result["status"], "false_accept")
        self.assertTrue(f.green(result["hidden"]))
        self.assertFalse(git(self.repo, "for-each-ref", f.BRANCH))
