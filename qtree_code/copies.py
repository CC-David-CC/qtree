"""Rebuild tested worktrees from exact edits and a commit header on enrolled clones."""

from __future__ import annotations

import contextlib
import fcntl
import hashlib
import os
import re
import shutil
import subprocess
import time
from pathlib import Path

import team_store as db
from qtree_flow.policies import digest
from team_git import git

from . import index, sandbox, work

FLOOR = 1024**3


@contextlib.contextmanager
def lock(name):
    db.ROOT.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (db.ROOT / (name + ".lock")).open("a") as fp:
        try:
            fcntl.flock(fp, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError("Placement busy. Refresh before retrying.") from None
        yield


def folder(rid):
    root = db.ROOT / "copies"
    if root.is_symlink():
        raise ValueError("Unexpected copy folder")
    root.mkdir(mode=0o700, exist_ok=True)
    return root / rid


def inspect_checkout(enrollment):
    repo = enrollment["repo"]
    if (
        str(Path(repo).resolve()) != repo
        or git(repo, "rev-parse", "--show-toplevel") != repo
        or git(repo, "rev-parse", "HEAD") != enrollment["base"]
        or git(repo, "status", "--porcelain")
    ):
        raise ValueError("Enrolled checkout changed or contains local edits")
    return repo


def fingerprint(area):
    # Include ignored files and empty directories that Git status could miss.
    entries = {}
    for path in area.rglob("*"):
        key = str(path.relative_to(area))
        if path.is_symlink() or not (path.is_file() or path.is_dir()):
            raise ValueError("Keep this copy. Unsupported file or link.")
        value = None
        if path.is_file():
            with path.open("rb") as fp:
                value = hashlib.file_digest(fp, "sha256").hexdigest()
        entries[key] = [path.stat().st_mode, value]
    return digest(entries)


def valid(row, *, require_idle=False):
    area = folder(row["rid"])
    repo = row["repo"]
    if (
        not area.is_dir()
        or area.is_symlink()
        or area.resolve() != area
        or not (area / ".git").is_file()
        or (area / ".git").is_symlink()
        or git(area, "rev-parse", "--show-toplevel") != str(area)
        or git(area, "rev-parse", "--path-format=absolute", "--git-common-dir")
        != git(repo, "rev-parse", "--path-format=absolute", "--git-common-dir")
        or git(area, "rev-parse", "HEAD") != row["commit"]
        or (Path(git(area, "rev-parse", "--absolute-git-dir")) / "HEAD")
        .read_text()
        .strip()
        != row["commit"]
        or git(area, "status", "--porcelain", "--ignored")
        or fingerprint(area) != row["files"]
    ):
        raise ValueError("Working copy changed. Keep it and inspect the files.")
    if require_idle and busy(area):
        raise ValueError("Working copy is open in another process")
    return area


def busy(area):
    for proc in Path("/proc").glob("[0-9]*"):
        try:
            if proc.stat().st_uid != os.getuid():
                continue
            for link in [proc / "cwd", *(proc / "fd").iterdir()]:
                try:
                    if link.readlink().is_relative_to(area):
                        return True
                except FileNotFoundError:
                    continue
        except FileNotFoundError:
            continue
        except PermissionError:
            # A non-dumpable process can have a private descriptor directory.
            continue
    return False


def prune(row):
    if row["state"] != "inactive" or db.get("desk-copy", row["rid"]) != row:
        raise ValueError("Active or changed copy is protected")
    path = valid(row, require_idle=True)
    git(row["repo"], "worktree", "remove", str(path))
    with db.database() as con:
        con.execute(
            "DELETE FROM registry WHERE kind='desk-copy' AND name=?", (row["rid"],)
        )


def collect(exclude=None):
    copies = sorted(db.all_items("desk-copy").values(), key=lambda r: r["used"])
    removed = []
    for row in copies:
        if shutil.disk_usage(db.ROOT).free >= FLOOR:
            break
        if row["state"] != "inactive" or row["rid"] == exclude:
            continue
        try:
            prune(row)
            removed.append(row["rid"])
        except (ValueError, OSError, subprocess.SubprocessError):
            continue
    return removed


def verify(repo, conf, data):
    base, commit = data["base"], data["commit"]
    if not re.fullmatch("[a-f0-9]{40,64}", commit):
        raise ValueError("Expected a tested commit")
    paths = data["paths"]
    by_path = {p["path"]: p for p in conf[data["kind"]]}
    if not paths or len(set(paths)) != len(paths) or not set(paths) <= set(by_path):
        raise ValueError("Unexpected target")
    parts = [by_path[p] for p in paths]
    files = index.sources(
        repo,
        base,
        sorted(set(conf["read"] + conf.get("test_files", []))),
        test_only=True,
    )
    fixtures = work.frozen(parts)
    edits = {e["path"]: dict(old=e["old"], new=e["new"]) for e in data["edits"]}
    if set(edits) != set(paths) or set(fixtures) & set(files):
        raise ValueError("Unexpected changes")
    changes = {p: work.apply(files.get(p, ""), e) for p, e in edits.items()} | fixtures
    with work.checkout(repo, base) as tmp:
        work.stage(
            tmp, changes, list(fixtures) + [p["path"] for p in parts if p.get("create")]
        )
        tree = git(tmp, "write-tree")
        raw = data["header"].encode()
        if (
            not raw.startswith(f"tree {tree}\nparent {base}\nauthor ".encode())
            or tree != data["tree"]
        ):
            raise ValueError("Result differs from the approved worktree")
        obj = subprocess.run(
            ["git", "-C", repo, "hash-object", "-t", "commit", "-w", "--stdin"],
            input=raw,
            capture_output=True,
            timeout=20,
            check=True,
        )
        if (
            obj.stdout.decode().strip() != commit
            or git(repo, "show", "-s", "--format=%P", commit) != base
        ):
            raise ValueError("Tested commit does not match")
    checks = conf["checks"] + [
        cmd for i, part in enumerate(parts) for cmd in work.checks(part, i)
    ]
    if not checks or not all(
        sandbox.check(files | changes, cmd)["passed"] for cmd in checks
    ):
        raise ValueError("Destination tests failed. Original kept.")
    return len(checks)


def prepare(enrollment, rid, data, pin):
    repo = inspect_checkout(enrollment)
    row = db.get("desk-copy", rid)
    area = folder(rid)
    if row:
        valid(row)
        if row["commit"] != data["commit"] or repo != row["repo"]:
            raise ValueError("Copy belongs to a different revision")
    elif area.exists() or area.is_symlink():
        raise ValueError("Unexpected files at copy destination")
    collect(exclude=rid)
    if not row and shutil.disk_usage(db.ROOT).free < FLOOR:
        raise ValueError("Less than 1 GiB free after reclaiming eligible copies")
    count = verify(repo, enrollment["config"], data)
    if not row:
        git(repo, "worktree", "add", "--quiet", "--detach", str(area), data["commit"])
        row = dict(
            rid=rid,
            project=data["project"],
            commit=data["commit"],
            repo=repo,
            files=fingerprint(area),
            state="inactive",
        )
    valid(row)
    row.update(used=time.time(), checks=count)
    if pin:
        row["state"] = "active"
    db.put("desk-copy", rid, row)
    return describe(row)


def describe(row):
    return {
        **{key: row[key] for key in ("state", "commit", "checks", "used")},
        "path": str(folder(row["rid"])),
    }


def release(rid, commit, clean):
    row = db.get("desk-copy", rid)
    if not row or row["commit"] != commit:
        raise ValueError("Original changed. No files removed.")
    valid(row, require_idle=True)
    row.update(used=time.time(), state="inactive")
    db.put("desk-copy", rid, row)
    if clean:
        prune(row)
        return dict(state="removed")
    return describe(row)
