"""Basic project acceptance tests. Every checkout and registry is disposable."""

import asyncio
import concurrent.futures
import contextlib
import fcntl
import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import team
import team_store as db
from qtree_code import basic, desk

ROOT = Path(__file__).resolve().parent
TEST = """import unittest
from weather import forecast

class Forecast(unittest.TestCase):
    def test_weather(self):
        self.assertEqual(forecast(), "rain")
"""
RAIN = 'def forecast(): return "rain"\n'
DRY = 'def forecast(): return "dry"\n'


class LocalProjects(unittest.TestCase):
    def setUp(self):
        self.home = Path(self.enterContext(tempfile.TemporaryDirectory()))
        self.state = self.home / "state"
        self.enterContext(
            patch.dict(
                os.environ,
                {
                    "HOME": str(self.home),
                    "XDG_STATE_HOME": str(self.state),
                    "QTREE_CONFIG": str(ROOT / "examples/hello/practice.toml"),
                    "GIT_CONFIG_NOSYSTEM": "1",
                },
            )
        )
        self.enterContext(patch.object(db, "ROOT", self.state / "qtree"))
        self.root = self.home / "Projects" / "weather"

    def cli(self, *args, rc=0):
        run = subprocess.run(
            [ROOT / "qtree", *args], text=True, capture_output=True, check=False
        )
        self.assertEqual(run.returncode, rc, run.stderr)
        return run.stdout

    def desk(self, op, *, agent=False, **params):
        request = {"op": op, "project": "weather", "params": params}
        return asyncio.run(desk.request(request, agent=agent))

    def tui(self, op, args="", *, native=True):
        return asyncio.run(
            team.ui(
                {
                    "thread": "project-test",
                    "project_ui": int(native),
                    "action": {"op": op, "args": args},
                }
            )
        )

    def test_desk_to_shell_to_qcodex(self):
        self.assertEqual(self.desk("init")["basic"], [])
        result = self.desk("basic-create", name="weather")
        self.assertEqual(Path(result["folder"]), self.root)
        self.assertEqual([p.name for p in self.root.iterdir()], [".git"])
        self.assertEqual(self.root.stat().st_mode & 0o077, 0)
        self.assertEqual(json.loads(self.cli("projects"))["weather"], db.HOME)
        self.assertEqual(
            self.tui("team-basic-open", "weather"), {"basic_chat": str(self.root)}
        )
        self.assertNotIn(
            "basic_chat", self.tui("team-basic-open", "weather", native=False)
        )
        (self.root / "weather.py").write_text(DRY)
        (self.root / "check_weather.py").write_text(TEST)
        self.assertEqual(self.desk("basic-source", path="weather.py")["text"], DRY)
        with contextlib.chdir(self.root):
            self.assertEqual(self.tui("project", "weather"), self.tui("team"))
            self.assertIn(
                "AssertionError", self.tui("team-basic-check", "weather")["body"]
            )
            self.assertIn("Failed", self.cli("status"))
            (self.root / "weather.py").write_text(RAIN)
            self.assertTrue(self.desk("basic-status")["stale"])
            self.assertIn("Passed", self.cli("check"))
            self.assertIn(
                "1 of 1 passed", self.tui("team-basic-result", "weather")["body"]
            )
        row = self.desk("basic-status")
        self.assertEqual([r["state"] for r in row["history"]], ["passed", "failed"])
        self.assertEqual(row["commit"], "")
        self.assertEqual(row["branch"], "main")
        self.assertFalse(row["stale"])
        self.assertEqual((self.root / "check_weather.py").read_text(), TEST)
        self.assertFalse((self.root / "__pycache__").exists())

    def test_name_or_explicit_empty_folder_only(self):
        folder = self.home / "local-empty"
        folder.mkdir()
        with contextlib.chdir(folder):
            self.cli("init")
            self.assertEqual(basic.folder("local-empty"), folder)
        prior = self.home / "prior"
        prior.mkdir()
        (prior / "untouched.txt").write_text("stay")
        with contextlib.chdir(prior):
            self.cli("init", rc=1)
        self.assertEqual([p.name for p in prior.iterdir()], ["untouched.txt"])
        self.root.mkdir(parents=True)
        with self.assertRaises(ValueError):
            basic.create("weather")
        self.assertEqual(list(self.root.iterdir()), [])
        for name in ["", "../bad", "a/b", "local", "-switch", "bad:name", "a" * 65]:
            with self.assertRaises(ValueError):
                basic.create(name)
        for parent in ["..", "/tmp", "a/../b", "a//b"]:
            with self.assertRaises(ValueError):
                basic.create("rain", parent=parent)
        self.cli("init", "rain", "--parent", "examples")
        self.assertEqual(basic.folder("rain"), self.home / "Projects/examples/rain")
        with self.assertRaises(ValueError):
            basic.create("nested", parent="examples/rain")

    def test_inactive_or_modified_checkout_rejected(self):
        basic.create("weather")
        with self.assertRaises(ValueError):
            self.tui("team-basic-check", "weather")
        for name in ["link", "project"]:
            with self.assertRaises(ValueError):
                db.put(name, "weather", {})
            db.put(name, name, "other")
            with self.assertRaises(ValueError):
                basic.create(name)
        moved = self.root.rename(self.root.with_name("backup"))
        self.root.symlink_to(moved, target_is_directory=True)
        with self.assertRaises(ValueError):
            self.desk("basic-status")
        self.root.unlink()
        self.root.mkdir()
        (self.root / ".git").mkdir()
        with self.assertRaises(ValueError):
            self.desk("basic-launch", tool="terminal")
        with self.assertRaises(ValueError):
            self.tui("team-basic-open", "weather")

    def test_no_implicit_authority_for_agents_or_team_jobs(self):
        self.tui("team-basic-create", "weather")
        data = self.desk("init", agent=True)
        self.assertEqual(data["basic"], [])
        self.assertNotIn("weather", data["projects"])
        self.assertNotIn(str(self.home), json.dumps(data))
        for op in [
            "basic-create",
            "basic-launch",
            "basic-source",
            "basic-status",
            "basic-check",
        ]:
            with self.assertRaises(ValueError):
                self.desk(op, agent=True)
        for op in ["jobs", "approve", "map", "preview", "place"]:
            with self.assertRaises(ValueError):
                self.desk(op)
        with self.assertRaises(ValueError):
            self.desk("basic-launch", tool="sh")
        with self.assertRaises(ValueError):
            self.desk("basic-check", argv=["echo", "wrong"])
        with self.assertRaises(ValueError):
            self.desk("basic-create", name="elsewhere", repo="/tmp")
        self.assertEqual(self.desk("basic-status")["history"], [])

    def test_no_leaks_and_no_partial_success(self):
        basic.create("weather")
        outside = self.home / "secret"
        outside.write_text("do not read")
        (self.root / "link").symlink_to(outside)
        (self.root / "copy").hardlink_to(outside)
        (self.root / ".env").write_text("hidden")
        (self.root / "auth.json").write_text("sensitive")
        (self.root / "data.dat").write_bytes(b"\x00")
        (self.root / "weather.py").write_text(RAIN)
        (self.root / "test_weather.py").write_text(TEST)
        row = self.desk("basic-check")
        self.assertEqual(row["history"][0]["state"], "incomplete")
        self.assertEqual(row["omitted"], ["auth.json", "copy", "data.dat", "link"])
        for p in [
            "link",
            "copy",
            "../secret",
            ".env",
            "auth.json",
            ".git/config",
            "/etc/passwd",
        ]:
            with self.assertRaises(ValueError):
                self.desk("basic-source", path=p)

    def test_only_saved_files_checked_even_before_commit(self):
        basic.create("weather")
        (self.root / "weather.py").write_text(RAIN)
        testdir = self.root / "tests"
        testdir.mkdir()
        (testdir / "weather_test.py").write_text(TEST)
        self.assertIn("Passed", self.cli("check", "weather"))
        git = [
            "git",
            "-C",
            self.root,
            "-c",
            "user.name=Test",
            "-c",
            "user.email=test@example.org",
        ]
        subprocess.run([*git, "add", "."], check=True)
        subprocess.run([*git, "commit", "-qm", "First known version"], check=True)
        row = self.desk("basic-status")
        self.assertFalse(row["stale"])
        self.assertTrue(row["commit"])
        self.assertTrue(all(not f["change"] for f in row["files"]))
        (self.root / "weather.py").write_text(DRY)
        row = self.desk("basic-status")
        self.assertTrue(row["stale"])
        self.assertIn("modified", [f["change"] for f in row["files"]])
        self.assertIn("Failed", self.cli("check", "weather", rc=1))
        subprocess.run([*git, "rm", "-q", "tests/weather_test.py"], check=True)
        self.assertIn(
            "deleted", [f["change"] for f in self.desk("basic-status")["files"]]
        )
        self.assertIn("No tests", self.cli("check", "weather", rc=1))

    def test_bad_test_evidence_never_passes(self):
        basic.create("weather")
        test = self.root / "test_weather.py"
        for body, state in [
            ("def test_bare(): pass", "no tests"),
            ("raise SystemExit(0)", "error"),
            ("raise RuntimeError('api_key=secret')", "incomplete"),
            ("raise RuntimeError('api_key' + '=secret')", "error"),
            (
                "import unittest\nclass Skip(unittest.TestCase):\n    @unittest.skip('todo')\n    def test_skip(self): pass",
                "incomplete",
            ),
            ("def broken(", "error"),
        ]:
            test.write_text(body)
            result = self.desk("basic-check")["history"][0]
            self.assertEqual(result["state"], state, result)
            self.assertNotIn("secret", result["detail"])
        for _ in range(6):
            test.unlink(missing_ok=True)
            row = self.desk("basic-check")
        self.assertEqual(len(row["history"]), 10)

    def test_simultaneous_create_and_duplicate_check(self):
        def create(_):
            try:
                basic.create("weather")
            except ValueError:
                return False
            return True

        with concurrent.futures.ThreadPoolExecutor(3) as pool:
            self.assertEqual(sum(pool.map(create, range(3))), 1)
        with (db.ROOT / "basic-weather.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            with self.assertRaisesRegex(ValueError, "already running"):
                self.desk("basic-check")

    def test_edit_during_check_marks_result_stale(self):
        basic.create("weather")
        file = self.root / "weather.py"
        file.write_text(RAIN)
        (self.root / "test_a.py").write_text(TEST)

        def change(files, *args, **kwargs):
            file.write_text(DRY)
            self.assertEqual(files["weather.py"], RAIN)
            return 0, '{"ran":1,"errors":0,"failed":0,"skipped":0}', "ok"

        with patch.object(basic.sandbox, "run", change):
            self.assertTrue(self.desk("basic-check")["stale"])


if __name__ == "__main__":
    unittest.main()
