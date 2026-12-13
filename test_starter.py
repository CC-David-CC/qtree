"""Exercise the same approval boundary from Desk and Qcodex, using an isolated home."""

import asyncio
import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import team
import team_store as db
import team_workflows
from qtree_code import desk, managed, service, work
from team_git import git


class FirstChange(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.enterContext(patch.object(db, "ROOT", root / "state"))
        self.repo = root / "hello"
        self.repo.mkdir()
        example = Path(__file__).parent / "examples/hello"
        self.profile = json.loads((example / "profile.json").read_text())
        git(self.repo, "init", "-b", "main")
        git(self.repo, "config", "user.name", "Tester")
        git(self.repo, "config", "user.email", "test@example.invalid")
        for name in self.profile["read"]:
            (self.repo / name).write_bytes((example / name).read_bytes())
        git(self.repo, "add", ".")
        git(self.repo, "commit", "-m", "Start")
        self.base = git(self.repo, "rev-parse", "HEAD")
        db.put("project", "hello", dict(repo=str(self.repo)))
        work.register("hello", self.profile)

    def cli(self, **action):
        return asyncio.run(team.ui(dict(thread="lesson", action=action)))

    def desk(self, op, agent=False, **kwargs):
        return asyncio.run(
            desk.request(dict(project="hello", op=op, **kwargs), agent=agent)
        )

    def choose(self, menu, index=0):
        return self.cli(**menu["options"][index]["action"])

    def test_desktop_and_terminal_handoffs(self):
        menu = self.cli(op="project", args="hello")
        self.assertEqual(menu["options"][0]["label"], "Fix the spelling")
        self.assertEqual(self.desk("jobs"), [])
        preview = self.choose(menu)
        self.assertIn('"Helo" → "Hello"', preview["body"])
        self.assertEqual(preview["options"][0]["label"], "Approve and run")
        action = preview["options"][0]["action"]
        spec = self.desk("starter")
        self.assertEqual(spec["rid"], action["run"])
        params = dict(key=spec["key"])
        draft = self.desk("starter-preview", agent=True, params=params)
        self.assertNotIn("proof", draft)
        job = self.desk("starter-preview", params=params)
        self.assertEqual(job["state"], "preview")
        typed = self.desk(
            "preview",
            params=dict(
                kind="fix", base=self.base, brief="Fix the spelling", edits=job["edits"]
            ),
        )
        self.assertEqual(typed["rid"], job["rid"])
        self.assertEqual(len(self.desk("jobs")), 1)
        self.assertEqual(job["budget"], 0)
        self.assertEqual(job["proof"], action["proof"])
        with self.assertRaises(ValueError):
            self.desk("approve", agent=True, rid=spec["rid"], proof=job["proof"])
        with self.assertRaises(ValueError):
            self.desk("approve", rid=spec["rid"], proof="invalid")
        self.desk("approve", rid=spec["rid"], proof=job["proof"])
        asyncio.run(team_workflows.coordinate(spec["rid"]))
        result = self.choose(self.cli(op="team"))
        self.assertIn("2 of 2 checks passed", result["body"])
        self.assertIn('print("Hello")', self.choose(result)["body"])
        self.assertIn('print("Helo")', self.choose(result, 1)["body"])
        self.assertEqual(git(self.repo, "rev-parse", "HEAD"), self.base)
        self.assertEqual(git(self.repo, "status", "--porcelain"), "")
        self.assertEqual(len(self.desk("jobs")), 1)
        self.assertEqual(self.desk("starter-preview", params=params)["charged"], 0)

    def test_discard_then_terminal_approval(self):
        self.cli(op="project", args="hello")
        action = self.desk("starter")
        first = self.desk("starter-preview", params={"key": action["key"]})
        self.choose(self.choose(self.cli(op="team")), 1)
        with self.assertRaisesRegex(ValueError, "changed"):
            self.desk("starter-preview", params={"key": action["key"]})
        second = self.desk(
            "starter-preview", params={"key": self.desk("starter")["key"]}
        )
        self.assertNotEqual(first["rid"], second["rid"])
        self.choose(self.choose(self.cli(op="team")))
        asyncio.run(team_workflows.coordinate(second["rid"]))
        self.assertEqual(self.desk("status", rid=first["rid"])["state"], "cancelled")
        self.assertEqual(
            self.desk("status", rid=second["rid"])["result"]["status"], "verified"
        )
        self.assertEqual(self.desk("starter")["rid"], second["rid"])

    def test_stale_and_wrong_project(self):
        params = dict(key=self.desk("starter")["key"])
        db.put("project", "other", dict(repo=str(self.repo)))
        work.register("other", self.profile)
        with self.assertRaisesRegex(ValueError, "changed"):
            asyncio.run(
                desk.request(
                    dict(project="other", op="starter-preview", params=params),
                    agent=False,
                )
            )
        git(self.repo, "commit", "--allow-empty", "-m", "New base")
        with self.assertRaisesRegex(ValueError, "changed"):
            self.desk("starter-preview", params=params)
        self.assertEqual(self.desk("jobs"), [])
        frozen = dict(key=self.desk("starter")["key"])
        db.put("frozen", "hello", True)
        with self.assertRaisesRegex(ValueError, "frozen"):
            self.desk("starter-preview", params=frozen)

    def test_profile_is_optional_and_cannot_target_tests(self):
        for bad in (
            dict(path="check_hello.py"),
            dict(old="absent"),
            dict(new="Helo"),
            dict(title=""),
            dict(new="a\nb"),
            dict(path="../hello.py"),
        ):
            with self.assertRaises(ValueError):
                work.register(
                    "hello",
                    dict(self.profile, starter={**self.profile["starter"], **bad}),
                )
        self.profile.pop("starter")
        work.register("hello", self.profile)
        self.assertIsNone(self.desk("starter"))
        self.assertEqual(self.desk("init")["guided"], [])
        self.cli(op="project", args="hello")
        self.assertEqual(self.cli(op="team")["title"], "Project team")

    def test_older_project_home_still_opens_the_proposal_inbox(self):
        self.cli(op="project", args="hello")
        with patch.object(
            service, "request", side_effect=[ValueError("Unknown action"), []]
        ):
            view = self.cli(op="fanout", args="--fix Review my change")
        self.assertEqual(view["title"], "Review proposals")
        self.assertEqual(self.desk("jobs"), [])

    def test_other_servers_are_monitor_only(self):
        for kind in ("codex", "qcodex"):
            for transient, description in (
                ("no", "qtree desk managed " + kind),
                ("yes", "personal server"),
            ):
                output = f"LoadState=loaded\nActiveState=active\nDescription={description}\nTransient={transient}\nInvocationID=other\nMainPID=1"
                with patch.object(
                    managed,
                    "command",
                    return_value=subprocess.CompletedProcess([], 0, stdout=output),
                ) as systemctl:
                    with self.assertRaises(ValueError):
                        managed.control(
                            dict(action="stop", kind=kind, instance="other")
                        )
                    self.assertEqual(systemctl.call_count, 1)
                    self.assertEqual(
                        systemctl.call_args.args[0][:3], ["systemctl", "--user", "show"]
                    )
