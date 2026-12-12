"""Produce the home profile in an isolated checkout of the known bad commit."""

import json
import subprocess

BEFORE = "c99c3dcc25692c57c8bd8bb5d76dd3b8a25340086103b089d8330195f0b1fb4b"

FIXTURE = """import json
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
import team_access as access


class Health(unittest.TestCase):
    def test_health_stdin(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "peers.json").write_text(json.dumps({"hosts": ["example"]}))
            reply = subprocess.CompletedProcess([], 0, "example\\n", "")
            with (
                patch.object(access, "BASE", root),
                patch.object(access.sys, "argv", ["access", "health"]),
                patch.object(access.socket, "gethostname", return_value="local"),
                patch.object(subprocess, "run", return_value=reply) as probe,
                patch("builtins.print"),
            ):
                access.main()
                probe.assert_called_once()
                self.assertEqual(probe.call_args.kwargs.get("stdin"), subprocess.DEVNULL)
                self.assertTrue(probe.call_args.kwargs["capture_output"])
                self.assertEqual(probe.call_args.kwargs["timeout"], 15)
"""

if __name__ == "__main__":
    if (
        subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
        != BEFORE
    ):
        raise SystemExit("Select the isolated pre-fix revision")
    files = [
        p
        for p in subprocess.check_output(["git", "ls-files"], text=True).splitlines()
        if not p.startswith(".")
    ]
    modules = [
        p[:-3]
        for p in files
        if p.startswith("test_") and p.endswith(".py") and p != "test_team.py"
    ]
    # The historical Delivery suite itself needs bubblewrap. Run it in the
    # independently checked reference tree outside the nested namespace.
    print(
        json.dumps(
            dict(
                read=["team_access.py"],
                test_files=files,
                history=False,
                openai=True,
                checks=[
                    [
                        "python3",
                        "-m",
                        "unittest",
                        "-q",
                        *modules,
                        "test_team.Teams",
                        "test_qtree_case_0",
                    ]
                ],
                fix=[
                    dict(
                        path="team_access.py",
                        line=161,
                        goal="Disconnect the health probe's standard input explicitly using the null device. Preserve all other arguments and behavior.",
                        fixture=FIXTURE,
                    )
                ],
            )
        )
    )
