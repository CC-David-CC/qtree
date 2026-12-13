"""Level 5. Behavior checks and repository scope without assigned paths or order."""

from benchmarks.phase14.numbers import tests

PROJECT = "number-auto-lab"
BASE = "11d7597a058e20e7174df849c21cff814277fba4"
BRIEF = "Add an option to generate numbers in reverse order in the library, CLI and guide. Preserve existing behavior."
TEST = r"""import json
import subprocess
import sys
import unittest
from pathlib import Path

from maker import make


class Generator(unittest.TestCase):
    def test_default(self):
        self.assertEqual(make(4), [0, 1, 2, 3])
        self.assertEqual(make(3, start=5, step=2, reverse=False), [5, 7, 9])

    def test_reversed(self):
        self.assertEqual(make(3, start=5, step=2, reverse=True), [9, 7, 5])
        self.assertEqual(make(4, start=6, step=-3, reverse=True), [-3, 0, 3, 6])

    def test_empty(self):
        self.assertEqual(make(0, reverse=True), [])

    def test_error(self):
        for n in (0,3):
            with self.assertRaises(ValueError):
                make(n, step=0, reverse=True)


class Command(unittest.TestCase):
    def invoke(self, *args):
        return subprocess.run([sys.executable, "numbers_cli.py", *args],
                              text=True, capture_output=True, check=False, timeout=5)

    def test_values(self):
        result = self.invoke("3","--start","5","--step","2","--reverse")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), [9,7,5])
        self.assertIn("--reverse",self.invoke("--help").stdout)

    def test_invalid(self):
        p = self.invoke("0","--reverse","--step","0")
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("step", p.stderr.lower())
        self.assertNotIn("Traceback", p.stderr)


class Guide(unittest.TestCase):
    def test_examples(self):
        guide = Path("USAGE.md").read_text()
        for phrase in ("--reverse","reverse=True","[9, 7, 5]"):
            self.assertIn(phrase,guide)
"""
CROSS = r"""import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
import runpy

root = Path.cwd() / "numbers"
sys.path.insert(0, str(root))
import maker


class Together(unittest.TestCase):
    def test_range(self):
        for n in (0, 1, 7):
            for step in (-4, -1, 1, 3):
                p = subprocess.run([sys.executable, "numbers_cli.py", str(n), "--start", "-3",
                                    "--step", str(step), "--reverse"], cwd=root, text=True,
                                   capture_output=True, check=True, timeout=5)
                self.assertEqual(json.loads(p.stdout), [-3 + i * step for i in reversed(range(n))])

    def test_cli_uses_library(self):
        with patch.object(maker, "make", return_value=[101]) as call, \
             patch.object(sys, "argv", ["numbers_cli.py", "3","--reverse"]):
            try:
                runpy.run_path(str(root / "numbers_cli.py"), run_name="__main__")
            except SystemExit as e:
                self.assertIn(e.code, (None, 0))
            call.assert_called_once()
            self.assertIs(call.call_args.kwargs.get("reverse"),True)
"""


def profiles():
    paths = ["maker.py", "checker.py", "numbers_cli.py", "USAGE.md", "guide.txt"]
    return {
        PROJECT: dict(
            read=paths + ["test_reverse.py"],
            auto_for={PROJECT: dict(write=paths)},
            test_files=["test_numbers.py", "test_qtree_examples_0.py", "test_steps.py"],
            checks=tests("test_numbers", "test_qtree_examples_0", "test_steps"),
            max_cc=150000,
            per_request=24000,
            semantic=False,
            history=False,
            workers=["qwen4-llm-60-gpu", "qwen4-llm-49-gpu", "qwen4-r730-gpu"],
            automatic=dict(
                name="reverse",
                members=dict(numbers=PROJECT),
                terms=["reverse"],
                outcomes=[
                    dict(
                        id="sequence",
                        repo="numbers",
                        description="Library make accepts reverse=False by default. With reverse=True return the generated sequence in reverse order, also for negative step. Preserve step validation and empty sequences.",
                        checks=tests("test_reverse.Generator"),
                    ),
                    dict(
                        id="flag",
                        repo="numbers",
                        description="Command line exposes --reverse as an optional flag and forwards reverse as a keyword to the library. Keep JSON output, help and step errors.",
                        checks=tests("test_reverse.Command"),
                    ),
                    dict(
                        id="usage",
                        repo="numbers",
                        description="In the existing user-facing Markdown usage guide keep the old examples and signature. Document reverse=True and --reverse with working examples for count 3, start 5, step 2 giving [9, 7, 5].",
                        checks=tests("test_reverse.Guide"),
                    ),
                ],
                tests=dict(numbers={"test_reverse.py": TEST}),
                fixtures={"combined.py": CROSS},
                checks=tests("acceptance.combined"),
            ),
        )
    }
