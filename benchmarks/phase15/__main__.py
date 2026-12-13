"""Operator-only registration and scripted qualification of disposable Git copies."""

import argparse
import asyncio
import json
import re
from pathlib import Path

import team_git
import team_store as db
import team_workflows as api
from qtree_code import flow, work
from qtree_flow import Action, Engine, Worker
from qtree_harness.registry import strict_json
from team_git import git

from . import numbers, projects

LEVELS = {"5": numbers, "6": projects}


def register(root, level):
    lab = LEVELS[level]
    anchors = {
        numbers.PROJECT: (numbers.BASE, "maker.py"),
        projects.PROJECT: (projects.BASE, "qtree"),
        projects.CLIENT: (projects.CLIENT_BASE, "qcodex/test_team.py"),
    }
    members = [projects.CLIENT, projects.PROJECT] if level == "6" else [lab.PROJECT]
    policies = {}
    for member in members:
        repo = root / member
        base, anchor = anchors[member]
        if (
            repo.is_symlink()
            or not (repo / ".git").is_dir()
            or git(repo, "remote")
            or git(repo, "status", "--porcelain")
            or git(repo, "rev-parse", "HEAD") != base
            or git(repo, "branch", "--show-current") != "main"
            or db.get("frozen", member)
            or db.get("link", member)
        ):
            raise ValueError("Use a clean, isolated lab at the pinned revision")
        policy = team_git.policy(repo, [anchor], [], None, None)
        team_git.snapshot(policy, "read")
        policies[member] = policy
    profiles = (
        numbers.profiles()
        if level == "5"
        else projects.profiles(root / projects.PROJECT, root / projects.CLIENT)
    )
    for k, conf in profiles.items():
        existing = db.get("code-policy", k)
        if (
            db.get("project", k) not in (None, policies[k])
            or existing
            and existing != dict(repo=policies[k]["repo"], policy=conf)
        ):
            raise ValueError("Refusing to replace an existing project or profile")
    rows = []
    for k, conf in profiles.items():
        db.put("project", k, policies[k])
        rows.append(work.register(k, conf))
    return rows


def scripted(level, replies, serial):
    """Local fixtures have no service dispatch or network inference capability."""
    lab = LEVELS[level]
    directory = api.directory()

    def respond(call, data):
        prompt = data["prompt"]
        assignment = re.search(r"\nAssignment \w+ in ([^\n]+)", prompt)
        if assignment:
            return json.dumps(replies["files"][assignment[1]])
        ids = {
            repo + "/" + path: int(i)
            for i, repo, path in re.findall(r"^(\d+) (\w+) (\S+) ", prompt, re.M)
        }
        changes = [
            dict(ch, file=ids[ch["file"]], after=[ids[x] for x in ch.get("after", [])])
            for ch in replies["changes"]
        ]
        return json.dumps(dict(changes=changes))

    backend = (
        [
            Worker("fixture-" + str(i), capabilities=("webos",))
            for i in range(1 if serial else 2)
        ],
        Action(respond, "webos", repeatable=True, description="Local scripted replies"),
    )
    plan = flow.plan(
        directory,
        lab.PROJECT,
        dict(kind="build", brief=lab.BRIEF, serial=serial, auto=True),
        backend=backend,
        save=False,
    )
    ctx = plan["scope"]["context"]
    ctx.update(service=0, qualification="scripted")
    with Engine(directory, **flow.config(ctx, backend)) as e:
        row = e.j.create(**plan, project=lab.PROJECT)
        rid = row["rid"]
        e.approve(rid, row["proof"])
        asyncio.run(e.run(rid))
        result = api.brief(e.j, rid)
    replay = api.dispatch("replay", project=lab.PROJECT, rid=rid)
    if result["charged"] or result["reserved"] or replay["new_cc"]:
        raise ValueError("Unexpected qualification cost")
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["register", "scripted"])
    parser.add_argument("level", choices=LEVELS)
    parser.add_argument(
        "path",
        type=Path,
        help="Parent of the lab repositories for register, private JSON answer file for scripted",
    )
    parser.add_argument("--serial", action="store_true")
    args = parser.parse_args()
    if args.mode == "register":
        result = register(args.path.resolve(strict=True), args.level)
    else:
        result = scripted(args.level, strict_json(args.path.read_text()), args.serial)
    print(json.dumps(result))
    if args.mode == "scripted" and result["state"] != "completed":
        raise SystemExit(1)


if __name__ == "__main__":
    main()
