"""Private task exchange. Independently verify Git objects and rerun checks at home."""

import asyncio
import json
import re
import shlex
import tempfile
from pathlib import Path

import team_access
import team_engine as engine
import team_git as git
import team_queue as queue
import team_store as db


def endpoint(project):
    if not re.fullmatch("[A-Za-z0-9][A-Za-z0-9_-]{0,63}", project):
        raise ValueError("Bad exchange project")
    exchange = json.loads((team_access.BASE / "peers.json").read_text())["exchange"]
    if not re.fullmatch(team_access.HOST, exchange):
        raise ValueError("Bad exchange host")
    return f"ssh://{exchange}/{project}.git"


def transport(folder, *args):
    cmd = shlex.join(["ssh", "-F", str(team_access.BASE / "config")])
    return git.git(folder, "-c", "core.sshCommand=" + cmd, *args)


def check_base(profile):
    url = endpoint(profile["project"])
    if profile["exchange"] != url or transport(
        db.ROOT, "ls-remote", "--refs", url, "refs/heads/main"
    ).split() != [profile["base"], "refs/heads/main"]:
        raise ValueError("Exchange does not have the approved base")


def ref(task):
    name = "refs/heads/task/" + task["rid"] + "/" + task["part"]
    import team_gate

    if not re.fullmatch(team_gate.REF, name):
        raise ValueError("Unexpected task ref")
    return name


def current(task):
    out = transport(
        db.ROOT, "ls-remote", "--refs", task["profile"]["exchange"], ref(task)
    ).split()
    if not out:
        return None
    if len(out) != 2 or out[1] != ref(task) or not re.fullmatch("[0-9a-f]{40}", out[0]):
        raise ValueError("Unexpected response from exchange")
    return out[0]


def replacement(raw, original):
    text = raw.strip()
    if text.startswith("```json") and text.endswith("```"):
        text = text[7:-3]
    change = json.loads(text)
    if (
        not isinstance(change, dict)
        or set(change) != {"old", "new"}
        or not all(isinstance(v, str) for v in change.values())
    ):
        raise ValueError("Expected one replacement")
    old = change["old"]
    if not old or original.count(old) != 1:
        raise ValueError("No unique match in approved file")
    value = original.replace(old, change["new"])
    engine.safe_text(value)
    if value == original:
        raise ValueError("No change proposed")
    return value


def work_policy(task, repo):
    p = task["profile"]
    name = task["path"]
    if name not in p["paths"] or p["paths"][int(task["part"].split("-")[1])] != name:
        raise ValueError("Wrong task file")
    return {
        "repo": repo,
        "base": p["base"],
        "paths": [name],
        "checks": p["parts"].get(name, p["checks"]),
    }


def checkout(task, root):
    ref(task)
    p = task["profile"]
    check_base(p)
    repo = root / "source"
    transport(
        root,
        "clone",
        "--no-checkout",
        "--no-tags",
        "--single-branch",
        "--branch",
        "main",
        "--",
        p["exchange"],
        str(repo),
    )
    if git.git(repo, "rev-parse", "HEAD") != p["base"]:
        raise ValueError("Changed exchange base")
    git.git(repo, "config", "user.name", "qtree on " + db.HOME)
    git.git(repo, "config", "user.email", "qtree@localhost")
    return work_policy(task, repo)


def propose(task, policy):
    name = task["path"]
    return engine.safe_text(
        "Use no tools. Suggest exactly one edit for "
        + name
        + ". Return only a JSON object "
        'with keys "old" and "new" for a single exact substring replacement. '
        "Return {} if no edit is required. Do not include markdown.\nRequest: "
        + task["prompt"]
        + "\nOriginal file "
        + name
        + ":\n"
        + git.files(policy)[name]
    )


def make_commit(task, root, policy, receipt):
    name = task["path"]
    content = replacement(receipt["answer"], git.files(policy)[name])
    return git.commit(policy, task["rid"], root / task["part"], name, content)


def send(task, policy, sha):
    published = current(task)
    if not published:
        transport(
            policy["repo"],
            "push",
            "--no-follow-tags",
            task["profile"]["exchange"],
            sha + ":" + ref(task),
        )
        published = current(task)
    if not published:
        raise ValueError("No published task")
    return published


def verify_at_home(task, repo, sha, receipt):
    if current(task) != sha:
        raise ValueError("Unconfirmed exchange commit")
    policy = work_policy(task, repo)
    name = task["path"]
    base = policy["base"]
    transport(
        repo,
        "fetch",
        "--no-tags",
        "--no-write-fetch-head",
        task["profile"]["exchange"],
        ref(task),
    )
    if (
        git.git(repo, "show", "-s", "--format=%P", sha) != base
        or git.git(repo, "diff", "--no-renames", "--name-only", base, sha) != name
    ):
        raise ValueError("Wrong parent or changed files")
    if (
        git.git(repo, "ls-tree", base, "--", name).split()[0]
        != git.git(repo, "ls-tree", sha, "--", name).split()[0]
    ):
        raise ValueError("Unexpected file mode")
    want = replacement(receipt["answer"], git.files(policy)[name])
    if git.files(dict(policy, base=sha))[name] != want:
        raise ValueError("Commit differs from settled task")
    with tempfile.TemporaryDirectory(dir=db.ROOT) as tmp:
        path = Path(tmp) / "review"
        git.git(repo, "worktree", "add", "--detach", str(path), sha)
        try:
            git.checks(path, policy)
        finally:
            git.git(repo, "worktree", "remove", str(path))


class Waiting(Exception):
    """Writer is still working. Let the home process incoming assignments."""


class Uncertain(Exception):
    """Operator should reconcile the writer's journal before retrying."""


def progress(run, rows):
    status = {}
    for row in rows:
        part = row["part"]
        receipt = json.loads(row["receipt"] or "null")
        if receipt:
            run.steps["writer-" + part] = dict(receipt, role="edit", kind="writer")
        status[part] = {
            "writer": row["writer"],
            "state": row["state"],
            "sha": row["sha"],
            "error": row["error"],
        }
    if status != run.w.get("tasks"):
        run.w["tasks"] = status
        run.save()


async def deliver(run):
    s = run.s["snapshot"]
    policy = db.get("project", run.s["project"])
    if not policy or any(s.get(k) != v for k, v in policy.items()):
        raise ValueError("Project policy changed")
    run.check()
    await asyncio.to_thread(check_base, queue.profile(run.s["project"], s))
    rows = queue.offer(run)
    progress(run, rows)
    if any(row["state"] == "uncertain" for row in rows):
        raise Uncertain(
            "Unconfirmed writer job. Check writer receipts before retrying."
        )
    if any(row["state"] == "failed" for row in rows):
        raise ValueError("Writer checks failed. Inspect task status.")
    if any(row["state"] not in ("posted", "skipped") for row in rows):
        raise Waiting()
    commits = []
    for row in rows:
        if row["state"] == "skipped":
            continue
        run.check()
        await asyncio.to_thread(
            verify_at_home,
            json.loads(row["body"]),
            s["repo"],
            row["sha"],
            json.loads(row["receipt"]),
        )
        commits.append(row["sha"])
    if not commits:
        raise ValueError("No safe change proposed")
    run.w["commits"] = commits
    run.save()
    return commits
