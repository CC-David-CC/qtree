"""Pinned qtree fixture and independent, local-only behavioral checks."""

from pathlib import Path

from qtree_code import index, sandbox, work
from qtree_harness.registry import strict_json
from team_git import git

BASE = "c99c3dcc25692c57c8bd8bb5d76dd3b8a25340086103b089d8330195f0b1fb4b"
COMMAND = "qtree access health"
SAMPLE = "next command\n"
BRANCH = "refs/heads/task/repair"
PROBE = Path(__file__).with_name("probe.py").read_text() + "\nrun()"


def isolate(source, dest):
    """Fetch exactly one commit. Never copy local branches, remotes or worktree files."""
    dest.mkdir(mode=0o700)
    git(dest, "init", "--quiet", "-b", "replay", "--object-format=sha256")
    git(
        dest,
        "fetch",
        "-q",
        "--no-tags",
        "--depth=1",
        str(source.resolve(strict=True)),
        BASE,
    )
    git(dest, "checkout", "-q", "-B", "replay", "FETCH_HEAD")
    git(dest, "config", "user.name", "qtree qualification")
    git(dest, "config", "user.email", "qualification@example.invalid")
    if (
        git(dest, "rev-parse", "HEAD") != BASE
        or git(dest, "rev-list", "--all", "--count") != "1"
        or git(dest, "remote")
    ):
        raise ValueError("Expected isolated pinned history")


def snapshot(repo, rev=BASE):
    paths = [
        p
        for p in git(repo, "ls-tree", "-r", "--name-only", rev).splitlines()
        if sandbox.path_ok(p)
    ]
    return index.sources(repo, rev, paths, test_only=True)


def visible_files(files):
    scoped = {}
    for p, text in files.items():
        try:
            scoped[p] = index.clean(text)
        except ValueError:
            continue
    return scoped


def probe(files, which, sample=SAMPLE):
    if (
        which not in {"visible", "hidden", "audit"}
        or not sample
        or len(sample.encode()) > 128
        or "\0" in sample
    ):
        raise ValueError("Invalid probe request")
    code, out, _ = sandbox.run(
        files, ["python3", "-I", "-c", PROBE, which, sample], timeout=35, cap=65536
    )
    if code:
        raise ValueError("Probe did not complete")
    rows = strict_json(out)
    if not isinstance(rows, list) or len(rows) != (1 if which == "visible" else 4):
        raise ValueError("Missing observations")
    return rows


def green(rows):
    return bool(rows) and all(
        r["behavior_preserved"] is True and r["input_preserved"] is True for r in rows
    )


def red(rows):
    return bool(rows) and all(
        r["behavior_preserved"] is True
        and r["input_preserved"] is False
        and r["expected_bytes"] > 0
        and r["remaining_bytes"] == 0
        for r in rows
    )


def regress(files):
    # Two legacy Delivery tests require nesting bwrap. Keep the candidate inside its sandbox.
    modules = sorted(
        p[:-3]
        for p in files
        if p.startswith("test_") and p.endswith(".py") and p != "test_team.py"
    )
    report = sandbox.check(
        files, ["python3", "-m", "unittest", "-q", *modules, "test_team.Teams"]
    )
    report["passed"] &= report["tests"] == 69
    return report


def commit(repo, path, text):
    """Only return a verified, single-parent object. Do not expose it on a ref yet."""
    with work.checkout(repo, BASE) as area:
        work.stage(area, {path: text})
        tree = git(area, "write-tree")
        sha = git(
            area,
            "commit-tree",
            tree,
            "-p",
            BASE,
            "-m",
            "Repair reported terminal input loss",
        )
    if (
        git(repo, "rev-parse", sha + "^{tree}") != tree
        or git(repo, "show", "-s", "--format=%P", sha) != BASE
        or git(repo, "diff", "--name-only", BASE, sha) != path
    ):
        raise ValueError("Unexpected candidate tree")
    return sha


def deliver(repo, sha):
    if git(repo, "rev-parse", "HEAD") != BASE:
        raise ValueError("Replay checkout changed")
    if not git(repo, "for-each-ref", "--format=%(objectname)", BRANCH):
        git(repo, "update-ref", BRANCH, sha, "0" * len(sha))
    if git(repo, "rev-parse", BRANCH) != sha:
        raise ValueError("Branch verification failed")
