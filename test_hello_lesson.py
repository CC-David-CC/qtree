"""Exercise the public first lesson with isolated state and no fleet credentials."""

import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent
EXAMPLE = ROOT / "examples/hello"


class HelloLesson(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.repo = self.home / "Projects/qtree-lessons/hello"
        self.env = {
            "HOME": tmp.name,
            "PATH": os.environ["PATH"],
            "QTREE_CONFIG": str(EXAMPLE / "practice.toml"),
            "GIT_CONFIG_NOSYSTEM": "1",
        }

    def call(self, *args, ok=True):
        proc = subprocess.run(
            args,
            cwd=ROOT,
            env=self.env,
            text=True,
            capture_output=True,
            stdin=subprocess.DEVNULL,
            timeout=45,
            check=False,
        )
        self.assertEqual(proc.returncode == 0, ok, proc.stderr)
        return proc.stdout

    def test_fresh_registration_and_repair(self):
        starter = (sys.executable, EXAMPLE / "start.py", "--register")
        self.call(*starter)
        self.call(*starter)
        self.assertEqual(self.call(sys.executable, self.repo / "hello.py"), "Helo\n")
        q = ROOT / "qtree"
        cmd = (q, "code", "--project", "hello")
        rev = self.call("git", "-C", self.repo, "rev-parse", "HEAD").strip()
        patch = self.home / "edit.json"
        patch.write_text(
            json.dumps(
                dict(
                    kind="fix",
                    brief="Fix the spelling",
                    base=rev,
                    edits=[dict(path="hello.py", old="Helo", new="Hello")],
                )
            )
        )
        preview = json.loads(self.call(*cmd, "submit", patch))
        self.assertEqual(preview["budget"], 0)
        rid = preview["rid"]
        self.call(*cmd, "approve", rid, preview["proof"])
        self.call(q, "service", "once")
        row = json.loads(self.call(*cmd, "status", rid))
        self.assertEqual((row["state"], row["charged"]), ("completed", 0))
        result = row["code"]["result"]
        self.assertEqual(result["status"], "verified")
        self.assertTrue(result["suite"][0]["passed"])
        self.assertTrue(result["requirements"][0]["reports"][0]["passed"])
        self.assertEqual(
            self.call("git", "-C", self.repo, "show", result["branch"] + ":hello.py"),
            'print("Hello")\n',
        )
        self.assertEqual(
            self.call("git", "-C", self.repo, "rev-parse", "HEAD").strip(), rev
        )
        self.assertEqual(self.call("git", "-C", self.repo, "status", "--porcelain"), "")

    def test_refuses_existing_files_and_unknown_project(self):
        self.repo.mkdir(parents=True)
        f = self.repo / "hello.py"
        f.write_text("existing\n")
        self.call(sys.executable, EXAMPLE / "start.py", "--register", ok=False)
        self.assertEqual(f.read_text(), "existing\n")
        self.assertFalse((self.repo / ".git").exists())
        self.call(ROOT / "qtree", "desk", "--no-open", "--project", "hello", ok=False)
