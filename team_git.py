"""Pinned, allowlisted Git operations. All generated content is treated as data."""

import asyncio
import json
import os
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

import team_store as db
from team_engine import safe_text


def git(path, *args, binary=False):
    cmd = [
        "git",
        "-C",
        str(path),
        "-c",
        "core.hooksPath=/dev/null",
        "-c",
        "commit.gpgSign=false",
        *args,
    ]
    run = subprocess.run(
        cmd,
        capture_output=True,
        check=False,
        timeout=120,
        env={**os.environ, "GIT_TERMINAL_PROMPT": "0"},
    )
    if run.returncode:
        raise ValueError("Git refused " + args[0] + ". Inspect the project home.")
    return run.stdout if binary else run.stdout.decode().strip()


def identity(repo, *, fixture=False):
    """Use the Git identity of the operator, including deliberate repository overrides."""
    try:
        for kind in ("AUTHOR", "COMMITTER"):
            git(repo, "-c", "user.useConfigOnly=true", "var", "GIT_" + kind + "_IDENT")
    except ValueError:
        if fixture:
            git(repo, "config", "user.name", "qtree qualification")
            git(repo, "config", "user.email", "qualification@example.invalid")
            return
        raise ValueError(
            "Configure your Git user.name and user.email on this host before creating a tested branch"
        ) from None


def policy(repo, paths, checks, remote, branch):
    root = Path(repo).expanduser().resolve(strict=True)
    if Path(git(root, "rev-parse", "--show-toplevel")) != root:
        raise ValueError("Use the repository root")
    if not paths or len(set(paths)) != len(paths):
        raise ValueError("Select unique, explicit tracked files")
    for name in paths:
        if (
            not re.fullmatch(r"[a-zA-Z0-9_][a-zA-Z0-9_./-]*", name)
            or any(not p or p.startswith(".") for p in name.split("/"))
            or name.endswith((".key", ".pem"))
        ):
            raise ValueError(
                "Use explicit relative project paths without hidden components"
            )
    if bool(remote) != bool(branch):
        raise ValueError("Specify both remote and destination branch")
    if remote:
        if not re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_-]*", remote):
            raise ValueError("Use a configured Git remote")
        git(root, "check-ref-format", "--branch", branch)
    if any(not c or not c[0] for c in checks):
        raise ValueError("Use a fixed test command")
    return {
        "repo": str(root),
        "paths": paths,
        "checks": checks,
        "remote": remote,
        "branch": branch,
    }


def destination(s):
    url = git(s["repo"], "remote", "get-url", "--push", "--all", s["remote"])
    if (
        "\n" in url
        or not url
        or url.startswith("-")
        or git(s["repo"], "remote", "get-url", s["remote"]) != url
    ):
        raise ValueError("Use one matching fetch and push endpoint")
    ref = "refs/heads/" + s["branch"]
    data = git(
        s["repo"], "ls-remote", "--exit-code", "--refs", s["remote"], ref
    ).split()
    if len(data) != 2 or data[1] != ref:
        raise ValueError("Missing destination branch")
    return db.digest(url), data[0]


def snapshot(policy, mode):
    repo = policy["repo"]
    s = dict(policy, base=git(repo, "rev-parse", "HEAD^{commit}"))
    if mode != "read" and (not s["checks"] or not shutil.which("bwrap")):
        raise ValueError("Edits require registered checks and bubblewrap")
    if mode == "publish":
        if not s["remote"]:
            raise ValueError("No registered delivery destination")
        s["endpoint"], head = destination(s)
        if head != s["base"]:
            raise ValueError("Remote differs from the selected base")
    validate(s, mode)
    material(s)
    return s


def validate(s, mode):
    repo = s["repo"]
    if git(repo, "rev-parse", "HEAD") != s["base"]:
        raise ValueError("Project advanced since preview")
    if mode != "read" and git(repo, "status", "--porcelain"):
        raise ValueError("Clean the project before editing")
    if mode == "publish" and destination(s) != (s["endpoint"], s["base"]):
        raise ValueError("Remote changed since approval")


def files(s):
    result = {}
    for name in s["paths"]:
        row = git(s["repo"], "ls-tree", s["base"], "--", name)
        if (
            not row.startswith(("100644 blob ", "100755 blob "))
            or row.split("\t")[-1] != name
        ):
            raise ValueError("Choose regular files from the selected commit")
        data = git(s["repo"], "show", s["base"] + ":" + name, binary=True).decode()
        safe_text(data)
        result[name] = data
    return result


def material(s):
    return safe_text(json.dumps(files(s), ensure_ascii=False))


def checks(folder, s):
    # Only tracked regular files in a disposable filesystem. No .git, credentials or network.
    for argv in s["checks"]:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            for name in git(folder, "ls-files", "-z", binary=True).decode().split("\0"):
                if not name:
                    continue
                src = folder / name
                if (
                    not src.is_file()
                    or src.is_symlink()
                    or not src.resolve().is_relative_to(folder)
                ):
                    raise ValueError("Test snapshot requires regular tracked files")
                (root / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(src, root / name)
            cmd = [
                "bwrap",
                "--unshare-all",
                "--die-with-parent",
                "--new-session",
                "--clearenv",
                "--ro-bind",
                "/usr",
                "/usr",
                "--proc",
                "/proc",
                "--dev",
                "/dev",
                "--tmpfs",
                "/tmp",
                "--setenv",
                "PATH",
                "/usr/bin:/bin",
                "--setenv",
                "HOME",
                "/tmp",
                "--bind",
                tmp,
                "/work",
                "--chdir",
                "/work",
            ]
            for d in ("bin", "lib", "lib64", "sbin"):
                if Path("/" + d).exists():
                    cmd.extend(["--ro-bind", "/" + d, "/" + d])
            result = subprocess.run(
                [*cmd, "--", *argv],
                timeout=180,
                check=False,
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
            )
            if result.returncode:
                raise ValueError("Required check failed: " + argv[0])


def commit(s, rid, area, name, content):
    if name not in s["paths"]:
        raise ValueError("File outside approved scope")
    safe_text(content)
    repo = s["repo"]
    git(repo, "worktree", "add", "-b", f"task/{rid}/{area.name}", str(area), s["base"])
    path = area / name
    if path.is_symlink() or not path.resolve().is_relative_to(area):
        raise ValueError("Unsafe file")
    path.write_text(content)
    git(area, "add", "--", name)
    if git(area, "diff", "--cached", "--name-only") != name:
        raise ValueError("Unexpected changed files or no change")
    checks(area, s)
    git(area, "commit", "-m", "Update " + name + " for " + rid)
    return git(area, "rev-parse", "HEAD")


def combine(s, rid, area, commits):
    git(
        s["repo"], "worktree", "add", "-b", f"task/{rid}/combined", str(area), s["base"]
    )
    for sha in commits:
        if git(area, "rev-parse", sha + "^") != s["base"]:
            raise ValueError("Wrong task base")
        git(area, "cherry-pick", sha)
    changed = set(git(area, "diff", "--name-only", s["base"], "HEAD").splitlines())
    if not changed or not changed.issubset(s["paths"]):
        raise ValueError("Change outside approved files")
    checks(area, s)
    if git(area, "status", "--porcelain"):
        raise ValueError("Integration checkout changed during checks")
    return git(area, "rev-parse", "HEAD")


def publish(s, sha):
    validate(s, "publish")
    git(s["repo"], "merge-base", "--is-ancestor", s["base"], sha)
    # Atomic comparison with the approved remote SHA. Ancestry above forbids rewrites.
    ref = "refs/heads/" + s["branch"]
    git(
        s["repo"],
        "push",
        "--no-follow-tags",
        "--force-with-lease=" + ref + ":" + s["base"],
        s["remote"],
        sha + ":" + ref,
    )
    if destination(s) != (s["endpoint"], sha):
        raise ValueError("Delivery receipt could not be confirmed")


async def deliver(run):
    s = run.s["snapshot"]
    if "delivery" in run.w:
        receipt = run.w["delivery"]
        if receipt.get("checks") != "passed" or not receipt.get("commit"):
            raise ValueError("Inspect existing delivery state before continuing")
        if run.s["mode"] == "publish" and not receipt["published"]:
            if destination(s) == (s["endpoint"], receipt["commit"]):
                receipt["published"] = True
            else:
                raise ValueError(
                    "Unconfirmed publication. Review the destination before retrying"
                )
        return
    if s.get("writers"):
        import team_exchange

        commits = await team_exchange.deliver(run)
    else:
        originals = files(s)
        commits = []
        for i, (name, original) in enumerate(originals.items()):
            text = await run.worker(
                f"edit-{i}",
                "edit",
                run.s["gpu"],
                "For this request "
                + run.s["question"]
                + " propose one exact replacement in "
                + name
                + '. Reply only JSON {"old":"unique original text","new":"replacement"} or {} if unchanged.\n'
                + original,
            )
            change = json.loads(text)
            if not change:
                continue
            old = change["old"]
            if not old or original.count(old) != 1:
                raise ValueError("Ambiguous replacement")
            run.check()
            sha = await asyncio.to_thread(
                commit,
                s,
                run.rid,
                run.folder / f"part-{i}",
                name,
                original.replace(old, change["new"]),
            )
            commits.append(sha)
            run.w["commits"] = commits
            run.save()
    if not commits:
        raise ValueError("No safe change proposed")
    run.check()
    sha = await asyncio.to_thread(combine, s, run.rid, run.folder / "combined", commits)
    validate(s, run.s["mode"])
    run.w["delivery"] = {
        "commit": sha,
        "checks": "passed",
        "published": False,
        "base": s["base"],
        "commands": s["checks"],
    }
    changed = git(s["repo"], "diff", "--name-only", s["base"], sha).splitlines()
    run.w["delivery"]["files"] = changed
    run.w["assessment"] = {"answer": run.w.get("answer"), "basis": run.w.get("basis")}
    run.w["answer"] = (
        "Combined "
        + str(len(commits))
        + " tested commits into "
        + sha
        + ". Changed "
        + ", ".join(changed)
        + "."
    )
    run.w["basis"] = (
        "Passed integration checks at " + sha + " · " + json.dumps(s["checks"])
    )
    run.w["verified"] = True
    run.save()
    if run.s["mode"] == "publish":
        run.check()
        await asyncio.to_thread(publish, s, sha)
        run.w["delivery"]["published"] = True
        run.save()
