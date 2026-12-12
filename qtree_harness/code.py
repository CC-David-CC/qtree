"""An isolated, reproducible one-file assignment. Never import a worker's program."""

import ast
import hashlib
import operator
import subprocess
import tempfile
from pathlib import Path

BASE = "def add(a, b): return a - b\n"
FIX = "def add(a, b): return a + b\n"
TESTS = ((2, 3, 5), (-2, 5, 3), (0, 0, 0), (9, -10, -1))
OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul}


def sha(text):
    return hashlib.sha256(text.encode()).hexdigest()


def check(source, seed=BASE):
    proof = dict(compiled=False, static=False, tests=False, scope=False, commit=False)
    if (
        not isinstance(source, str)
        or not isinstance(seed, str)
        or len(seed) > 512
        or source == seed
        or len(source.encode()) > 512
        or not source.isascii()
    ):
        return proof
    try:
        module = ast.parse(source)
        compile(module, "add.py", "exec")
    except (SyntaxError, ValueError, RecursionError):
        return proof
    proof["compiled"] = True
    # Only permit the exact ASTs of arithmetic expressions in this exercise.
    matches = {
        ast.dump(ast.parse(FIX.replace("+", symbol))): fn
        for symbol, fn in zip("+-*", OPS.values())
    }
    operation = matches.get(ast.dump(module))
    if not operation:
        return proof
    proof.update(
        static=True,
        tests=all(operation(a, b) == out for a, b, out in TESTS),
        cases=len(TESTS),
    )
    if not proof["tests"]:
        return proof
    with tempfile.TemporaryDirectory() as root:

        def git(*args):
            return subprocess.check_output(
                ["git", "-c", "core.hooksPath=/dev/null", *args],
                cwd=root,
                timeout=10,
                env={
                    "PATH": "/usr/bin:/bin",
                    "HOME": root,
                    "GIT_CONFIG_NOSYSTEM": "1",
                    **{
                        f"GIT_{kind}_{key}": val
                        for kind in ("AUTHOR", "COMMITTER")
                        for key, val in dict(
                            DATE="2001-01-01T00:00:00Z",
                            NAME="Fixture",
                            EMAIL="test@example.invalid",
                        ).items()
                    },
                },
            ).decode()

        git("init", "-q", "--template=", "--object-format=sha1", "-b", "task")
        path = Path(root) / "add.py"

        def commit(text, msg):
            path.write_bytes(text.encode())
            git("add", "--", "add.py")
            git("commit", "-qm", msg)
            return git("rev-parse", "HEAD").strip()

        base = commit(seed, "Seed")
        head = commit(source, "Repair addition")
        proof.update(
            scope=git("diff", "--name-only", base, head) == "add.py\n",
            commit=git("rev-list", "--parents", "-1", head).split() == [head, base]
            and git("show", head + ":add.py") == source,
            base=base,
            head=head,
            sha256=sha(source),
            patch=git("diff", base, head),
        )
        git("fsck", "--strict", "--no-dangling")
    return proof
