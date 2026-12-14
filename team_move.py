"""Move one quiescent project. Keep old approvals and receipts read-only."""

import hashlib
import json
import re
from pathlib import Path

import team_git as git
import team_store as db


def digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def inspect(name):
    policy = db.get("project", name)
    if not policy:
        raise ValueError("Run this command on the current project home")
    with db.database() as con:
        rows = con.execute(
            "SELECT id,state FROM runs WHERE json_extract(spec,'$.project')=?", (name,)
        ).fetchall()
    with db.database() as con:
        archived = con.execute(
            "SELECT COUNT(*) FROM archives WHERE project=?", (name,)
        ).fetchone()[0]
    from qtree_flow import Journal

    with Journal(db.ROOT / "workflows") as journal:
        workflows = journal.db.execute(
            """
            SELECT rid,state,reserved,EXISTS(
                SELECT 1 FROM attempts a WHERE a.rid=r.rid AND a.state IN ('active','unknown')
            ) AS unsettled FROM runs r WHERE project=?""",
            (name,),
        ).fetchall()
        blocked = [
            r["rid"]
            for r in workflows
            if r["unsettled"] or r["reserved"] or r["state"] in db.ACTIVE
        ]
        # A member of another project's active build must remain available.
        blocked.extend(
            r[0]
            for r in journal.db.execute(
                """
            SELECT DISTINCT r.rid FROM runs r, json_each(r.scope,'$.context.members') AS m
            WHERE r.project!=? AND json_extract(m.value,'$.project')=?
            AND r.state IN ('queued','running','settling','paused')""",
                (name, name),
            )
        )
    repo = policy["repo"]
    return {
        "project": name,
        "home": db.HOME,
        "base": git.git(repo, "rev-parse", "HEAD"),
        "frozen": db.get("frozen", name, False),
        "dirty": bool(git.git(repo, "status", "--porcelain")),
        "runs": len(rows),
        "archived": archived,
        "workflows": len(workflows),
        "blockers": blocked
        + [r["id"] for r in rows if r["state"] in (*db.ACTIVE, "paused")],
        "writers": policy.get("writers", []),
        "reconfigure_publish": bool(policy["remote"]),
    }


def pack(name, directory):
    info = inspect(name)
    if info["dirty"] or info["blockers"]:
        raise ValueError("Clean the project and settle outstanding runs before packing")
    repo = Path(db.get("project", name)["repo"])
    directory = Path(directory).expanduser().resolve()
    if directory.is_relative_to(repo):
        raise ValueError("Use a private directory outside the project")
    directory.mkdir(mode=0o700)
    with db.database() as con:
        con.execute("BEGIN IMMEDIATE")
        rows = con.execute(
            "SELECT id,state FROM runs WHERE json_extract(spec,'$.project')=?", (name,)
        ).fetchall()
        if any(r["state"] in (*db.ACTIVE, "paused") for r in rows):
            raise ValueError("A run started while preparing the move")
        con.execute(
            "INSERT OR REPLACE INTO registry VALUES('frozen',?,'true')", (name,)
        )
        con.execute(
            "UPDATE runs SET state='cancelled',stop=1 WHERE state='preview' AND json_extract(spec,'$.project')=?",
            (name,),
        )
        old = [
            json.loads(r[0])
            for r in con.execute("SELECT data FROM archives WHERE project=?", (name,))
        ]
    records = old + [db.read(r["id"]) for r in rows]
    policy = db.get("project", name)
    bundle = directory / "history.bundle"
    git.git(repo, "bundle", "create", str(bundle), "HEAD", "--branches")
    git.git(repo, "bundle", "verify", str(bundle))
    if git.git(repo, "rev-parse", "HEAD") != info["base"] or git.git(
        repo, "status", "--porcelain"
    ):
        raise ValueError(
            "Project changed during export. Keep it frozen and repeat to a fresh location."
        )
    from qtree_flow.transfer import export_project

    manifest = {
        "workflows": export_project(db.ROOT / "workflows", name),
        "code_policy": (db.get("code-policy", name) or {}).get("policy"),
        "object_format": git.git(repo, "rev-parse", "--show-object-format"),
        "schema": 1,
        "project": name,
        "home": db.HOME,
        "base": info["base"],
        "branch": git.git(repo, "symbolic-ref", "--short", "HEAD"),
        "bundle": digest(bundle),
        "policy": {
            k: v for k, v in policy.items() if k not in ("repo", "remote", "branch")
        },
        "records": records,
    }
    path = directory / "project.json"
    path.write_text(json.dumps(manifest, sort_keys=True))
    return {
        "project": name,
        "base": info["base"],
        "runs": len(records),
        "frozen": True,
        "digest": digest(path),
        "bytes": bundle.stat().st_size + path.stat().st_size,
    }


def restore(name, directory, repo, expected):
    if db.get("project", name) or db.get("basic", name):
        raise ValueError("Project already has a home here")
    root = Path(directory).expanduser().resolve(strict=True)
    manifest = root / "project.json"
    bundle = root / "history.bundle"
    if digest(manifest) != expected:
        raise ValueError("Wrong project digest")
    data = json.loads(manifest.read_text())
    if (
        data["schema"] != 1
        or data["project"] != name
        or data["bundle"] != digest(bundle)
    ):
        raise ValueError("Project or Git bundle changed")
    repo = Path(repo).expanduser().resolve()
    if repo.exists():
        raise ValueError("Choose a new checkout path")
    for r in data["records"]:
        if (
            not re.fullmatch("run-[a-f0-9]{20}", r["id"])
            or r["state"] not in ("completed", "cancelled", "failed")
            or r["spec"]["project"] != name
            or db.digest(r["spec"]) != r["proof"]
        ):
            raise ValueError("Invalid or unsettled historical run")
    repo.mkdir(mode=0o700, parents=True)
    fmt = data.get("object_format", "sha1")
    if fmt not in ("sha1", "sha256"):
        raise ValueError("Unknown project object format")
    git.git(repo, "init", "--object-format=" + fmt, "--initial-branch", data["branch"])
    git.git(repo, "bundle", "verify", str(bundle))
    git.git(
        repo,
        "fetch",
        "--no-tags",
        "--update-head-ok",
        str(bundle),
        "refs/heads/*:refs/heads/*",
    )
    if git.git(repo, "rev-parse", "HEAD") != data["base"]:
        raise ValueError("Bundle HEAD differs from the approved revision")
    git.git(repo, "fsck", "--full")
    git.git(repo, "read-tree", "HEAD")
    git.git(repo, "checkout-index", "--all")
    policy = dict(data["policy"], repo=str(repo), remote=None, branch=None)
    git.policy(repo, policy["paths"], policy["checks"], None, None)
    git.snapshot(policy, "read")
    for record in data["records"]:
        delivery = record["work"].get("delivery")
        if delivery:
            git.git(repo, "cat-file", "-e", delivery["commit"] + "^{commit}")
    if "workflows" in data:
        from qtree_flow.transfer import import_project

        import_project(db.ROOT / "workflows", name, data["workflows"])
    with db.database() as con:
        con.execute("BEGIN IMMEDIATE")
        if con.execute(
            "SELECT 1 FROM registry WHERE kind='basic' AND name=?", (name,)
        ).fetchone():
            raise ValueError("A Basic project already uses this name")
        if data.get("code_policy"):
            con.execute(
                "INSERT INTO registry VALUES('code-policy',?,?)",
                (name, json.dumps(dict(repo=str(repo), policy=data["code_policy"]))),
            )
        con.execute(
            "INSERT INTO registry VALUES('project',?,?)", (name, json.dumps(policy))
        )
        con.execute(
            "INSERT OR REPLACE INTO registry VALUES('frozen',?,'true')", (name,)
        )
        con.execute("DELETE FROM registry WHERE kind='link' AND name=?", (name,))
        for record in data["records"]:
            if con.execute("SELECT 1 FROM runs WHERE id=?", (record["id"],)).fetchone():
                raise ValueError("Conflicting local run")
            con.execute(
                "INSERT INTO archives VALUES(?,?,?)",
                (record["id"], name, json.dumps(record)),
            )
            con.execute(
                "DELETE FROM registry WHERE kind='route' AND name=?", (record["id"],)
            )
    return {
        "project": name,
        "base": data["base"],
        "runs": len(data["records"]),
        "frozen": True,
        "previous": data["home"],
    }


def command(action, name, **data):
    if action == "pack":
        return pack(name, data["directory"])
    if action == "restore":
        return restore(name, data["directory"], data["repo"], data["digest"])
    info = inspect(name)
    if action == "activate":
        if info["dirty"] or info["blockers"]:
            raise ValueError("Inspect unresolved changes before activation")
        from qtree_flow.transfer import activate

        activate(db.ROOT / "workflows", name)
        db.put("frozen", name, False)
        return inspect(name)
    return info
