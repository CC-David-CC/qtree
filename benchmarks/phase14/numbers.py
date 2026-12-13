"""Level 5. An assigned library, CLI and documentation change with behavioral tests."""

PROJECT = "number-build-lab"
BASE = "451f5a731de290ccb28dc486fe0da239fe216a6a"
BRIEF = "Add configurable increments to the Number Lab generator and expose them through a documented command line."
TEST = r"""import json
import subprocess
import sys
import unittest
from pathlib import Path

from maker import make


class Generator(unittest.TestCase):
    def test_defaults(self):
        self.assertEqual(make(4), [0, 1, 2, 3])
        self.assertEqual(make(3, start=-1), [-1, 0, 1])

    def test_increment(self):
        self.assertEqual(make(3, start=5, step=2), [5, 7, 9])

    def test_descend(self):
        self.assertEqual(make(4, start=6, step=-3), [6, 3, 0, -3])

    def test_empty(self):
        self.assertEqual(make(0, start=5, step=2), [])

    def test_zero(self):
        with self.assertRaises(ValueError):
            make(3, step=0)


class Command(unittest.TestCase):
    def invoke(self, *args):
        return subprocess.run([sys.executable, "numbers_cli.py", *args],
                              text=True, capture_output=True, check=False, timeout=5)

    def test_values(self):
        for args, expected in [
            (["4"], [0, 1, 2, 3]),
            (["3", "--start", "5", "--step", "2"], [5, 7, 9]),
            (["3", "--start", "2", "--step", "-5"], [2, -3, -8]),
            (["0", "--step", "2"], []),
        ]:
            p = self.invoke(*args)
            self.assertEqual(p.returncode, 0, p.stderr)
            self.assertEqual(json.loads(p.stdout), expected)

    def test_zero(self):
        p = self.invoke("3", "--step", "0")
        self.assertNotEqual(p.returncode, 0)
        self.assertIn("step", p.stderr.lower())
        self.assertNotIn("Traceback", p.stderr)


class Guide(unittest.TestCase):
    def test_examples(self):
        guide = Path("USAGE.md").read_text()
        for phrase in ("make(n, start=0, step=1)", "numbers_cli.py 3 --start 5 --step 2",
                       "[5, 7, 9]", "zero"):
            self.assertIn(phrase, guide)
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
                                    "--step", str(step)], cwd=root, text=True, capture_output=True,
                                   check=True, timeout=5)
                self.assertEqual(json.loads(p.stdout), [-3 + i * step for i in range(n)])

    def test_cli_uses_library(self):
        with patch.object(maker, "make", return_value=[101]) as call, \
             patch.object(sys, "argv", ["numbers_cli.py", "3", "--start", "4", "--step", "2"]):
            try:
                runpy.run_path(str(root / "numbers_cli.py"), run_name="__main__")
            except SystemExit as e:
                self.assertIn(e.code, (None, 0))
            call.assert_called_once()
"""


def tests(*names):
    return [["python3", "-m", "unittest", "-q", *names]]


def profiles():
    return {
        PROJECT: dict(
            read=["maker.py", "numbers_cli.py", "USAGE.md", "test_steps.py"],
            test_files=[
                "test_numbers.py",
                "test_qtree_examples_0.py",
                "checker.py",
                "guide.txt",
            ],
            checks=tests("test_numbers", "test_qtree_examples_0"),
            max_cc=120000,
            per_request=24000,
            semantic=False,
            history=False,
            workers=["qwen4-llm-60-gpu", "qwen4-llm-49-gpu", "qwen4-r730-gpu"],
            assembly=dict(
                name="steps",
                members=dict(numbers=PROJECT),
                parts=[
                    dict(
                        id="generator",
                        repo="numbers",
                        path="maker.py",
                        goal="Implement make(n, start=0, step=1). Return a list of n integers with that signed increment. Reject zero step with ValueError mentioning step. Preserve existing calls. Update the docstring.",
                        checks=tests("test_steps.Generator"),
                    ),
                    dict(
                        id="command",
                        repo="numbers",
                        path="numbers_cli.py",
                        create=True,
                        needs=["generator"],
                        goal="Implement an argparse CLI using maker.make. Accept positional integer count n, optional --start (0) and --step (1). Print a JSON array. On step 0 exit nonzero with a clear step error on stderr and no traceback.",
                        checks=tests("test_steps.Command"),
                    ),
                    dict(
                        id="guide",
                        repo="numbers",
                        path="USAGE.md",
                        needs=["generator"],
                        goal="Write a short Markdown guide covering existing calls, positive and negative steps, zero count and the error for a zero step, with working command examples.",
                        required=[
                            "make(n, start=0, step=1)",
                            "numbers_cli.py 3 --start 5 --step 2",
                            "[5, 7, 9]",
                            "zero",
                        ],
                        checks=tests("test_steps.Guide"),
                    ),
                ],
                tests=dict(numbers={"test_steps.py": TEST}),
                fixtures={"combined.py": CROSS},
                checks=tests("acceptance.combined"),
            ),
        )
    }


# Follow-up run. Same files, baseline and acceptance tests, explicit package layout.
TYPED_BRIEF = BRIEF + (
    " Repository layout: numbers is only a repository label. The files maker.py and "
    "numbers_cli.py are siblings at the working directory root. There is no numbers "
    "package. The command runs as python3 numbers_cli.py. Import directly from maker. "
    "Keep the implementation concise."
)

REVIEW_BRIEF = TYPED_BRIEF + (
    " Document that zero count gives [] only with a valid nonzero step. "
    "A zero step always raises ValueError, even for make(0, step=0). "
    "Give both cases. Use precise example headings and make each copyable CLI example accurate."
)
