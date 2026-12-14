"""Restricted browser operations over enrolled qtree connections."""

import asyncio
import json
import subprocess
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import team
import team_access
import team_store as db
from qtree_flow import webos
from qtree_flow.spec import RUN
from qtree_harness.registry import keys
from team_git import git

from . import release, service, starter, work


def project_info(project):
    repo, conf = work.policy(project)
    base = git(repo, "rev-parse", "HEAD")
    roles = {}
    for kind in ("fix", "build"):
        parts = conf.get(kind, [])
        if (
            not parts
            or kind == "fix"
            and conf.get("diagnose")
            or kind == "build"
            and conf.get("assembly")
        ):
            continue
        roles[kind] = [
            {
                k: v
                for k, v in p.items()
                if k
                in (
                    "path",
                    "goal",
                    "create",
                    "checks",
                    "target",
                    "examples",
                    "required",
                )
            }
            for p in parts
        ]
    target = conf.get("install")
    if target:
        root = release.location(project, target["name"])
        target = dict(
            target, current=release.active(root), destination=str(root / "current")
        )
    return dict(
        base=base,
        roles=roles,
        checks=conf["checks"],
        files=conf["read"],
        install=target,
        workers=conf.get("workers", []),
        per_request=conf.get("per_request", 18000),
        lab=bool(conf.get("automatic") or conf.get("assembly") or conf.get("diagnose")),
    )


async def fleet():
    async def host(name):
        try:
            r = await asyncio.wait_for(team.request(name, "activity"), 14)
            if r["host"] == name:
                return dict(r, online=True)
        except (OSError, ValueError, TimeoutError, KeyError, RuntimeError):
            pass
        return dict(host=name, online=False, jobs=[], services={}, processes=[])

    hosts = sorted(team.FLEET.clients, key=lambda n: (n != db.HOME, n))
    return dict(
        time=time.time(),
        hosts=await asyncio.gather(*(host(h) for h in hosts)),
        inference_hosts=sorted(team.FLEET.inference_hosts),
    )


def gauges(*, separate=False):
    def gauge(host):
        try:
            data = subprocess.run(
                [*team_access.SSH, host, "python3 -I -"],
                input=Path(__file__).with_name("resources.py").read_bytes(),
                capture_output=True,
                timeout=7,
                check=True,
            )
            return host, json.loads(data.stdout)
        except (OSError, subprocess.SubprocessError, ValueError):
            return host, None

    targets = team.FLEET.inference_hosts
    if separate:
        # The dashboard already obtains dual-role hosts' metrics over the enrolled channel.
        targets = targets - team.FLEET.clients
    with ThreadPoolExecutor(max_workers=6) as pool:
        return dict(pool.map(gauge, sorted(targets)))


def compute():
    rows = webos.discover(webos.launcher(), include_readers=True)
    return [
        dict(
            id=w.id,
            host=w.host,
            processor=w.processor,
            slots=w.slots,
            context=w.context,
            price=w.price,
        )
        for w in rows
    ]


def summary(row):
    c = row.get("code", {})
    return dict(
        **{
            k: row[k]
            for k in (
                "rid",
                "name",
                "project",
                "state",
                "charged",
                "reserved",
                "budget",
                "created",
                "updated",
            )
        },
        brief=c.get("brief", row["name"]),
        kind=c.get("kind", "workflow"),
        supervised=bool(c.get("supervised")),
        stage=c.get("stage"),
        scripted=bool(c.get("qualification")),
        workers=c.get("workers", []),
    )


def details(row, agent):
    c = row.get("code", {})
    value = c.get("result") or {}
    if not isinstance(value, dict):
        value = {}
    part = {
        k: c[k]
        for k in (
            "base",
            "compare",
            "catalog",
            "checks",
            "edits",
            "starter",
            "bundle",
            "installation",
            "requirements",
            "rejections",
            "strategy",
            "plan",
            "read",
            "paths",
        )
        if k in c
    }
    out = {
        k: value[k]
        for k in (
            "status",
            "reason",
            "base",
            "branch",
            "commit",
            "tree",
            "files",
            "artifact",
            "checks",
            "suite",
            "requirements",
            "repositories",
            "citations",
            "evidence",
            "unresolved",
            "destination",
            "host",
            "run",
        )
        if k in value
    }
    if c.get("supervised") and row["state"] == "preview":
        part.update(rates=row["scope"]["costs"]["rates"])
        if not agent:
            part["proof"] = row["proof"]
    return dict(
        summary(row),
        **part,
        result=out,
        tasks=row["tasks"],
        attempts=row["attempts"],
        reason=row["reason"],
        concurrency=row["concurrency"],
    )


async def request(data, *, agent):
    keys(data, ["op"], ["project", "rid", "params", "proof"])
    op = data["op"]
    if not isinstance(op, str):
        raise ValueError("Choose a project operation.")
    if op == "init":
        from . import basic

        projects = team.projects()
        local = basic.listing()
        if agent:
            for item in local:
                projects.pop(item["name"], None)
        return dict(
            host=db.HOME,
            projects=projects,
            basic=[] if agent else local,
            projectRoot=None if agent else str(Path.home() / "Projects"),
            agent=agent,
            guided=starter.local_projects(),
        )
    if op.startswith("basic-"):
        from team_basic import desk_action

        return await asyncio.to_thread(desk_action, data, agent)
    if op == "fleet":
        return await fleet()
    if op == "gauges":
        return await asyncio.to_thread(
            gauges, separate=data.get("params") == {"separate": True}
        )
    if op == "compute":
        return await asyncio.to_thread(compute)
    if op == "server":
        if agent:
            raise ValueError("Server controls require the operator session")
        args = data.get("params", {})
        keys(args, ["host", "kind", "action", "instance"])
        if args["host"] not in team.FLEET.clients:
            raise ValueError("Select an enrolled host")
        return await team.request(
            args["host"],
            "desk-server",
            **{k: args[k] for k in ("kind", "action", "instance")},
        )
    project = data.get("project")
    if not isinstance(project, str) or project not in team.projects():
        raise ValueError("Select a linked project")
    if project in db.all_items("basic"):
        raise ValueError("Open the Basic project to work with its saved files and tests.")
    if op == "info":
        return await service.request(project, "code-info")
    if op == "starter":
        return await service.request(project, "code-starter")
    if op == "starter-preview":
        params = data.get("params", {})
        keys(params, ["key"])
        if not isinstance(params["key"], str):
            raise ValueError("Refresh to review this edit")
        rid = await service.request(project, "code-starter", key=params["key"])
        row = await service.request(project, "status", rid=rid)
        return details(row, agent)
    if op == "jobs":
        return [summary(r) for r in await service.request(project, "list")]
    params = data.get("params", {})
    if op == "map":
        keys(params, ["kind"], ["term", "path", "line", "limit", "member"])
        if params["kind"] not in (
            "files",
            "search",
            "source",
            "symbols",
            "changes",
            "callers",
            "tests",
            "coverage",
        ):
            raise ValueError("Unsupported source request")
        result = await service.request(
            project, "code-map", rid=data.get("rid"), params=params
        )
        # Job revisions may only exist in Git. Keep machine paths out of
        # agent responses, shared code maps and remote project views.
        if not agent and not data.get("rid"):
            local = db.get("project", project)
            if local:
                return dict(result, checkout=local["repo"])
        return result
    if op == "preview":
        keys(
            params,
            ["brief", "kind"],
            ["part", "base", "edits", "workers", "max_cc", "base_run"],
        )
        if params["kind"] not in ("build", "fix", "review", "research"):
            raise ValueError("Select a supervised job")
        # The longer form and the shortcut should reopen the same example.
        if params["kind"] == "fix" and project in starter.local_projects():
            item = await service.request(project, "code-starter")
            if item:
                expected = starter.request_for(item, item["base"])
                if "part" not in params and len(work.policy(project)[1]["fix"]) == 1:
                    expected.pop("part")
                if params == expected:
                    rid = await service.request(
                        project, "code-starter", key=item["key"]
                    )
                    return details(
                        await service.request(project, "status", rid=rid), agent
                    )
        row = await service.request(
            project, "preview", code=dict(params, mode="supervised")
        )
        return details(row, agent)
    rid = data.get("rid")
    if not isinstance(rid, str) or not RUN.fullmatch(rid):
        raise ValueError("Choose a workflow ID")
    row = await service.request(project, "status", rid=rid)
    if row["project"] != project:
        raise ValueError("Wrong project for this job")
    if op in ("places", "place"):
        if op == "place" and agent:
            raise ValueError("Only the operator can change placement")
        return await team.request(
            team.home(project),
            "desk-move",
            project=project,
            rid=rid,
            change=params if op == "place" else None,
        )
    if op == "status":
        return details(row, agent)
    if op == "replay":
        replay = await service.request(project, "replay", rid=rid)
        return {
            k: replay[k]
            for k in ("settled", "new_cc", "charged", "reserved")
            if k in replay
        }
    if agent:
        raise ValueError("This session can prepare and inspect jobs only")
    if op == "install":
        row = await service.request(
            project, "preview", code=dict(kind="install", source_run=rid)
        )
        return details(row, agent)
    if op not in ("approve", "cancel", "pause", "resume") or not row.get(
        "code", {}
    ).get("supervised"):
        raise ValueError("Use Qcodex for earlier lab workflows")
    if op == "approve" and (
        row["state"] != "preview" or data.get("proof") != row["proof"]
    ):
        raise ValueError("Review a fresh preview before approving")
    if op == "resume" and (row["state"] != "paused" or row["reason"] != "pause"):
        raise ValueError("Inspect recovery or approval in Qcodex")
    result = await service.request(
        project, op, rid=rid, proof=row["proof"] if op == "approve" else None
    )
    return details(result, agent)
