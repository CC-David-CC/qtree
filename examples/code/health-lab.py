"""Create a private, isolated end-to-end Fix bug exercise from a local qtree repository."""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from benchmarks.phase13 import fixture as f

# The project owns its test. All expected results are behavioral, independent of any patch.
TEST = (
    # Multiple scenarios share a disposable home in this single unittest.
    f.PROBE.removesuffix("\nrun()").replace(
        "mkdir(parents=True)", "mkdir(parents=True, exist_ok=True)"
    )
    + """
import unittest


class Terminal(unittest.TestCase):
    def test_input_and_existing_behavior(self):
        for scenario in ("visible", "hidden", "audit"):
            response = subprocess.run(
                [sys.executable, "-I", "-c", Path(__file__).read_text() + "\\nrun()", scenario, "next command\\n"],
                check=True, capture_output=True, text=True, timeout=35,
            )
            rows = json.loads(response.stdout)
            self.assertEqual(len(rows), 1 if scenario == "visible" else 4)
            for row in rows:
                self.assertTrue(row["behavior_preserved"], row)
                self.assertTrue(row["input_preserved"], "queued input lost")
"""
)


def profile(repo):
    files = f.snapshot(repo)
    read = sorted(f.visible_files(files))
    eligible = [p for p in read if p.endswith(".py") and not p.startswith("test_")]
    legacy = sorted(
        p[:-3]
        for p in files
        if p.startswith("test_") and p.endswith(".py") and p != "test_team.py"
    )
    return dict(
        read=read,
        test_files=sorted(set(files) - set(read)),
        history=False,
        semantic=False,
        workers=["qwen4-llm-60-gpu", "qwen4-llm-49-gpu"],
        max_cc=60000,
        per_request=12000,
        diagnose=dict(
            paths=eligible,
            fixture=TEST,
            marker="AssertionError: False is not true : queued input lost",
        ),
        checks=[
            [
                "python3",
                "-m",
                "unittest",
                "-q",
                *legacy,
                "test_team.Teams",
                "test_qtree_case_0",
            ]
        ],
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("destination", type=Path)
    args = parser.parse_args()
    f.isolate(args.source, args.destination)
    print(json.dumps(profile(args.destination), indent=2))
