"""Test a pinned application bundle, then activate it only after a second approval."""

from __future__ import annotations

import fcntl
import hashlib
import os
import tempfile
from pathlib import Path

import team_store as db
from qtree_flow.policies import digest
from qtree_flow.spec import name
from qtree_harness.registry import keys
from team_git import git

from . import index, sandbox, work


def validate(conf):
    target = conf["install"]
    keys(target, ["name", "files", "checks"])
    name(target["name"])
    paths = target["files"]
    if (
        not isinstance(paths, list)
        or not paths
        or len(paths) > 100
        or not all(sandbox.path_ok(p) and p in conf["read"] for p in paths)
        or len(set(paths)) != len(paths)
        or not target["checks"]
        or not conf["checks"]
    ):
        raise ValueError(
            "Register application sources, regression checks and bundle checks"
        )
    work.commands(target["checks"])


def fingerprint(files):
    return {k: hashlib.sha256(v.encode()).hexdigest() for k, v in sorted(files.items())}


def check_bundle(target, files):
    selected = {p: files[p] for p in target["files"]}
    hashes = fingerprint(selected)
    return dict(
        name=target["name"],
        files=hashes,
        sha256=digest(hashes),
        checks=[sandbox.check(selected, cmd) for cmd in target["checks"]],
    )


def location(project, target):
    # Only the local operator can register this name. There is no path argument.
    name(target)
    if not project.isascii() or not project.replace("-", "").replace("_", "").isalnum():
        raise ValueError("Invalid project")
    root = db.ROOT / "installed" / project / target
    for folder in (root.parent.parent, root.parent, root):
        if folder.is_symlink() or (folder.exists() and not folder.is_dir()):
            raise ValueError("Invalid local application directory")
    return root


def active(root):
    p = root / "current"
    if not p.is_symlink():
        if p.exists():
            raise ValueError("Install target is occupied")
        return None
    target = os.readlink(p)
    if (
        len(target) != 64
        or any(c not in "0123456789abcdef" for c in target)
        or not (root / target).is_dir()
        or (root / target).is_symlink()
    ):
        raise ValueError("Unknown installed version")
    return target


def verify_tree(root, manifest):
    if root.is_symlink() or not root.is_dir():
        raise ValueError("Missing application version")
    found = {}
    for path in root.rglob("*"):
        if path.is_symlink() or not (path.is_dir() or path.is_file()):
            raise ValueError("Unsafe installed file")
        if path.is_file():
            found[str(path.relative_to(root))] = hashlib.sha256(
                path.read_bytes()
            ).hexdigest()
    if found != manifest["files"]:
        raise ValueError("Installed bytes differ from verified bundle")


def current(ctx, *, recovering=False):
    spec = ctx["installation"]
    manifest = spec["artifact"]
    repo, conf = work.policy(ctx["project"])
    root = location(ctx["project"], manifest["name"])
    if (
        db.get("frozen", ctx["project"])
        or digest(conf) != ctx["profile"]
        or git(repo, "rev-parse", "HEAD") != ctx["head"]
        or git(repo, "rev-parse", "refs/heads/" + spec["branch"]) != spec["commit"]
        or git(repo, "rev-parse", spec["commit"] + "^{tree}") != spec["tree"]
        or spec["host"] != db.HOME
        or spec["destination"] != str(root / "current")
        or manifest["name"] != conf["install"]["name"]
        or manifest["sha256"] != digest(manifest["files"])
        or not manifest["checks"]
        or not all(x["passed"] for x in manifest["checks"])
    ):
        raise ValueError("Tested branch, target or policy changed")
    files = index.sources(repo, spec["commit"], conf["install"]["files"])
    if fingerprint(files) != manifest["files"]:
        raise ValueError("Tested application bytes changed")
    live = active(root)
    if live != spec["previous"] and not (recovering and live == manifest["sha256"]):
        raise ValueError("Installed version changed. Request a fresh preview")
    return root, files


def activate(ctx, call):
    spec = ctx["installation"]
    manifest = spec["artifact"]
    root = location(ctx["project"], manifest["name"])
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    with os.fdopen(
        os.open(root / ".lock", os.O_CREAT | os.O_RDWR | os.O_NOFOLLOW, 0o600), "r+b"
    ) as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        root, files = current(ctx, recovering=True)
        dest = root / manifest["sha256"]
        if not dest.exists():
            with tempfile.TemporaryDirectory(dir=root) as stage:
                tmp = Path(stage)
                for rel, text in files.items():
                    p = tmp / rel
                    p.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                    p.write_bytes(text.encode())
                    p.chmod(0o400)
                verify_tree(tmp, manifest)
                tmp.rename(dest)
        verify_tree(dest, manifest)
        current(ctx, recovering=True)
        if active(root) != dest.name:
            with tempfile.TemporaryDirectory(dir=root) as links:
                link = Path(links) / "current"
                link.symlink_to(dest.name)
                link.replace(root / "current")
        if active(root) != dest.name:
            raise ValueError("Could not confirm installed bundle")
        return dict(status="installed", **spec)


def prepare(j, project, rid):
    from qtree_flow.spec import RUN

    from . import flow

    if not isinstance(rid, str) or not RUN.fullmatch(rid):
        raise ValueError("Select a completed supervised change")
    row = j.run(rid)
    ctx = row["scope"]["context"]
    out = (row["result"] or {}).get("value") or {}
    if (
        row["project"] != project
        or row["state"] != "completed"
        or not ctx.get("supervised")
        or ctx["kind"] not in ("build", "fix")
        or out.get("status") != "verified"
        or not out.get("artifact")
    ):
        raise ValueError("Select a tested change with a registered install target")
    flow.replay(j, row)
    root = location(project, out["artifact"]["name"])
    spec = dict(
        run=rid,
        host=db.HOME,
        destination=str(root / "current"),
        previous=active(root),
        **{k: out[k] for k in ("artifact", "branch", "commit", "tree")},
    )
    if spec["previous"] == spec["artifact"]["sha256"]:
        raise ValueError("This version is already installed")
    result = dict(
        ctx,
        kind="install",
        brief="Install " + out["artifact"]["name"],
        installation=spec,
        requirements=[],
        paths=[],
        checks=[],
    )
    result.pop("edits", None)
    current(result)
    return result
