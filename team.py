"""Project homes, approvals and durable dispatch. CLI, native UI and MCP share this code."""

import argparse
import asyncio
import fcntl
import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

import fleet_config
import team_access as access
import team_engine as engine
import team_store as db

FLEET = fleet_config.load()
COMMAND = Path.home() / ".local/bin/qtree"


def project_name(name):
    if not re.fullmatch("[A-Za-z0-9][a-zA-Z0-9_-]{0,63}", name) or name == "local":
        raise ValueError("Choose a simple unique project name")
    return name


def projects():
    return {
        **db.all_items("link"),
        **{key: db.HOME for kind in ("project", "basic") for key in db.all_items(kind)},
    }


def home(project):
    if not project or project == "local":
        return db.HOME
    if project not in projects():
        raise ValueError("Use /projects to select a registered project")
    return projects()[project]


def route(rid):
    if not re.fullmatch("run-[a-f0-9]{20}", rid):
        raise ValueError("Use a run ID from /jobs")
    return db.get("route", rid, db.HOME)


async def locate(rid):
    host = route(rid)
    if db.get("route", rid):
        return host
    try:
        db.read(rid)
        return db.HOME
    except ValueError:
        pass
    found = []
    for target in sorted(set(db.all_items("link").values())):
        try:
            if await request(target, "exists", rid=rid):
                found.append(target)
        except (OSError, TimeoutError, ValueError):
            continue
    if len(found) != 1:
        raise ValueError("Run not found on one reachable linked home. Check /team.")
    db.put("route", rid, found[0])
    return found[0]


async def request(host, op, **data):
    packet = {"op": op, "home": host, "data": data}
    if host == db.HOME:
        return await local(packet)
    if host not in FLEET.clients:
        raise ValueError("Unregistered team host")
    command = (
        access.ssh(host)
        if access.BASE.exists()
        else FLEET.ssh(db.HOME, host, ["_team"])
    )
    proc = await asyncio.create_subprocess_exec(
        *command, stdin=-1, stdout=-1, stderr=-1
    )
    out, _ = await asyncio.wait_for(proc.communicate(json.dumps(packet).encode()), 210)
    if proc.returncode:
        raise ValueError(
            "Cannot reach "
            + host
            + ". Check SSH and the installed qtree. Check jobs before retrying."
        )
    result = json.loads(out)
    if "error" in result:
        raise ValueError(result["error"])
    return result["ok"]


async def local(packet):
    if packet["home"] != db.HOME:
        raise ValueError("Wrong project home")
    op, d = packet["op"], packet["data"]
    if op in ("profile", "pull", "start", "heartbeat", "proposal", "return"):
        import team_queue

        return team_queue.rpc(op, **d)
    if op in ("desk-move", "desk-copy", "desk-ticket"):
        from qtree_code import placement

        if op == "desk-copy":
            return await placement.receive(d)
        if op == "desk-ticket":
            return placement.ticket(**d)
        if not set(d) <= {"project", "rid", "change"}:
            raise ValueError("Unknown placement options")
        return await placement.dispatch(**d)
    if op == "desk-server":
        from qtree_code import managed

        return await asyncio.to_thread(managed.control, d)
    if op == "activity" and not d:
        from qtree_code import activity

        return await asyncio.to_thread(activity.inventory)
    if op == "flow":
        import team_workflows

        return team_workflows.dispatch(remote=True, **d)
    if op == "preview":
        return await engine.preview(**d)
    if op == "exists":
        try:
            db.read(d["rid"])
            return True
        except ValueError:
            return False
    if op == "describe":
        return {"home": db.HOME, "projects": list(db.all_items("project"))}
    if op == "jobs":
        return db.listing(**d)
    if op == "result":
        return db.read(d["rid"])
    if op == "approve":
        return db.approve(d["rid"], d["proof"])
    if op == "cancel":
        return db.cancel(d["rid"])
    if op == "feedback":
        row = db.read(d["rid"])
        job = row["work"]["steps"][d["step"]]
        if job["state"] != "done" or job["kind"] != "cpu":
            raise ValueError("Choose a completed CPU step")
        db.observe(row["id"], d["step"], job, d["verdict"])
        return db.scores()
    if op == "assignment":
        return await assignment(**d)
    raise ValueError("Unsupported project action")


async def assignment(rid, question, target, price, origin):
    if (
        origin not in FLEET.clients
        or origin == db.HOME
        or not re.fullmatch("run-[0-9a-f]{20}", rid)
    ):
        raise ValueError("Unrecognized assignment")
    engine.safe_text(question)
    if (
        not target.endswith("-gpu")
        or engine.usable(await engine.api("groups"), target)["cc_per_1000"] != price
    ):
        raise ValueError("Helper rates changed")
    spec = {
        "home": db.HOME,
        "origin": origin,
        "lead": "local",
        "mode": "assignment",
        "question": question,
        "gpu": target,
        "prices": {target: price},
    }
    try:
        row = db.read(rid)
    except ValueError:
        row = db.create(spec, rid)
    if row["spec"] != spec:
        raise ValueError("Conflicting assignment")
    return db.approve(rid, row["proof"])


async def preview(**params):
    target = home(params.get("project"))
    if params.get("previous") and await locate(params["previous"]) != target:
        raise ValueError("Select the same project home as the original run")
    # A native thread and its checkpoint belong to this app-server home only.
    if (
        params.get("project")
        and params.get("thread")
        and params.get("source") != "native"
    ):
        raise ValueError("Choose a project or a local saved thread")
    if params.get("project") or params.get("lead") == "openai":
        if params.get("thread") and params.get("source") != "native":
            raise ValueError("Choose a fresh brief or a saved local thread")
        params["thread"] = None
    for helper in params.get("helpers") or []:
        if helper == target or helper not in FLEET.clients:
            raise ValueError("Choose a different registered app-server host")
    row = await request(target, "preview", **params)
    db.put("route", row["id"], target)
    return row


async def jobs(project=None, thread=None):
    hosts = [home(project)] if project else sorted(set(projects().values()) | {db.HOME})

    async def query(host):
        try:
            rows = await request(host, "jobs", thread=thread, project=project)
            for item in rows:
                if host != db.HOME:
                    db.put("route", item["id"], host)
            return rows
        except (ValueError, OSError, TimeoutError):
            return [{"home": host, "state": "unreachable", "created": 0}]

    return sorted(
        [
            r
            for batch in await asyncio.gather(*(query(h) for h in hosts))
            for r in batch
        ],
        key=lambda r: -r["created"],
    )


def summary(row):
    spec, work = row["spec"], row["work"]
    lines = [
        f"{row['id']} · {spec['home']} · {row['state']} · {row['cc']:,} CC settled"
    ]
    if spec.get("workflow"):
        lines.append(
            "Workflow v1 · "
            + ("serial" if spec["serial"] else "up to 4 concurrent requests")
            + " · all reader results required"
        )
        if spec.get("strict_evidence"):
            lines.append(
                "Require pinned evidence. Allow one metered citation retry for malformed output."
            )
        if work.get("workflow_id"):
            lines.append("Trace " + work["workflow_id"])
    if work.get("delivery", {}).get("checks") == "passed":
        d = work["delivery"]
        lines.append(
            "Integration checks passed · "
            + d["commit"]
            + " · "
            + ("published" if d["published"] else "review on the project home")
        )
    if row.get("archived"):
        lines.append(
            "Read-only history from the previous home. Start a new request to rebuild context."
        )
    if row["state"] == "preview":
        lines.extend(
            [
                spec["question"],
                f"{spec['lead']} lead · {spec['gpu']} · {spec['mode']} · no overall CC cap",
                f"{spec.get('checks', 3)} checks, follow-ups while evidence improves, then synthesis.",
            ]
        )
        if spec["parent"]:
            lines.append("Saved turn " + spec["anchor"])
        else:
            lines.append("Fresh home thread. Share the brief and selected excerpt.")
        if spec["lead"] == "openai":
            lines.append(
                "OpenAI receives the brief, excerpt and findings. Separate OpenAI usage applies."
            )
        if spec["excerpt"]:
            lines.append("Excerpt: " + spec["excerpt"])
        if spec.get("previous"):
            lines.append("Reuse parent from " + spec["previous"])
        if spec["snapshot"]:
            p = spec["snapshot"]
            lines.append(f"{spec['project']} @ {p['base']} · " + ", ".join(p["paths"]))
            if spec["mode"] != "read":
                lines.append("Checks " + json.dumps(p["checks"]))
                if p.get("writers"):
                    lines.append("Eligible writers · " + ", ".join(p["writers"]))
                    lines.append(
                        "One fresh "
                        + spec["gpu"]
                        + " proposal per file on a writer. Allow reassignment of unstarted work and local checks."
                    )
                    lines.append(
                        "Exchange task commits via "
                        + p["exchange"]
                        + " · writer clones the tracked project."
                    )
                    lines.append("Part checks " + json.dumps(p["parts"]))
            if spec["mode"] == "publish":
                lines.append(
                    f"Publish to {p['remote']}/{p['branch']} · endpoint {p['endpoint']}"
                )
        for target, entry in spec["workers"].items():
            copy = entry["copy_cc"]
            warm = entry["warm_cc"]
            lines.append(
                target
                + f" · {entry.get('slots', 1)} slot"
                + ("s" if entry.get("slots", 1) != 1 else "")
                + " · copy "
                + ("1 CC/MiB rounded up" if copy is None else f"{copy} CC")
                + " · CPU warm-up "
                + ("metered up to quoted hold" if warm is None else f"≤ {warm} CC")
            )
        if spec.get("reuse_prefix"):
            lines.append(
                "Reuse the prepared instructions on this reader. No new preparation or transfer. Stop if evicted."
            )
        elif spec.get("gpu_prepare"):
            lines.append(
                "GPU prepares shared instructions once at listed token rates. "
                f"Changed data costs 1 CC/MiB rounded up, up to {spec['delta_limit']} CC. "
                "Requires the same parent. No automatic fallback."
            )
        if spec["helpers"]:
            lines.append("Separate GPU brief on " + ", ".join(spec["helpers"]))
        lines.append("CC per 1,000 tokens · new/output/disk/RAM/resident")
        for target, price in spec["prices"].items():
            lines.append(
                target
                + " "
                + " / ".join(
                    str(price[k])
                    for k in ("input", "output", "disk", "ram", "resident")
                )
            )
    for k, j in work["steps"].items():
        lines.append(f"{k} · {j['target']} · {j['state']} · {j.get('cc', '–')} CC")
        if j.get("side_proof") and j.get("state") == "done":
            s = j["side_proof"]
            lines.append(
                f"  {s['base']:,} parent + {s['shared']:,} shared · "
                f"{s['question']:,} question · {j['evaluated']:,} evaluated"
            )
            lines.append(
                f"  Prefix {s['prefix'][:12]} · reader {j['slot']} · receipt {j['receipt_hash'][:12]}"
            )
        if j.get("kind") == "delta" and j["state"] == "done":
            lines.append(
                f"  {j['size']:,} bytes sent · {j['full']:,} rebuilt · verified {j['prefix'][:12]}"
            )
        if j.get("kind") == "cpu" and j.get("state") == "done":
            reused = sum(j.get(k) or 0 for k in ("resident", "host_ram", "local_disk"))
            lines.append(
                f"  {reused:,} reused · {j['evaluated']:,} new · {j['seconds']}s"
            )
            if j.get("finish") == "length" or (
                not j.get("finish") and j.get("accepted") == 128
            ):
                lines.append("  Output limit reached. Check the source evidence.")
            lines.append("  " + j["answer"])
    for part, t in work.get("tasks", {}).items():
        lines.append(
            " · ".join(
                str(v)
                for v in (part, t["writer"], t["state"], t["sha"], t["error"])
                if v
            )
        )
    for k in (
        ("error",)
        if work.get("delivery", {}).get("checks") == "passed"
        and not work.get("assessment")
        else ("answer", "basis", "error")
    ):
        if work.get(k):
            lines.append(work[k])
    if work.get("claims"):
        lines.append(
            "Verified quotations from the pinned files."
            if work["verified"]
            else "Partial evidence."
        )
    for gap in work.get("unresolved", []):
        lines.append("Unresolved · " + gap)
    if work.get("delivery"):
        lines.append(json.dumps(work["delivery"]))
    return "\n".join(lines)


def option(label, detail="", **action):
    return {"label": label, "detail": detail, "action": action}


def menu(title, subtitle, options, **more):
    return dict(title=title, subtitle=subtitle, options=options, **more)


async def ui(data):
    a, thread = data["action"], data["thread"]
    op, arg = a["op"], a.get("args", "").strip()
    current = db.get("selected", thread)
    from qtree_code import ui as code_ui

    if op in ("project", "projects", "team") or op.startswith("team-basic-"):
        from team_basic import project_menu

        basic_view = project_menu(data, current)
        if basic_view is not None:
            return basic_view

    if op.startswith("team-code-"):
        return await code_ui.menu_for(a, current)
    if op == "fanout" and current:
        lab = arg.startswith("--lab ")
        if lab:
            arg = arg[6:].strip()
            a = dict(a, args=arg, lab=True)
        first = arg.split(maxsplit=1)[0] if arg else ""
        if first in {"--" + k for k in code_ui.JOBS}:
            return await code_ui.menu_for(a, current)
        if not lab and first not in ("--flow", "--harness"):
            if first == "--edit":
                return await code_ui.menu_for(dict(op="team-code-inbox"), current)
            if first.startswith("--"):
                raise ValueError(
                    "Use --research or --review for evidence. Earlier team modes require /fanout --lab followed by the original options."
                )
            return await code_ui.menu_for(
                dict(op="fanout", args="--research " + arg), current
            )
    if (
        op == "fanout"
        and arg.startswith(("--flow ", "--harness "))
        or op.startswith("team-flow-")
        or (
            op in ("result", "cancel", "team-watch")
            and (a.get("run") or arg).startswith("wf-")
        )
    ):
        import team_workflows

        return await team_workflows.ui(a, current)
    if op == "projects" or (op == "project" and not arg):
        return menu(
            "Project homes",
            "Only team work moves. This chat stays here.",
            [
                option(n, h, op="project", args=n)
                for n, h in {"local": db.HOME, **projects()}.items()
            ],
        )
    if op == "project":
        h = home(arg)
        db.put("selected", thread, None if arg == "local" else arg)
        if arg != "local" and h == db.HOME:
            from qtree_code.starter import local_projects

            if arg in local_projects() and (guided := await code_ui.guided(arg)):
                return guided
        return {"body": f"Team project {arg} · {h}. The current chat is unchanged."}
    if op in ("team", "team-all"):
        if current and op == "team":
            guided = await code_ui.guided(current)
            if guided:
                return guided
        return menu(
            "Project team",
            f"{current or 'local chat'} · {home(current)} · "
            + ("Supervised project jobs" if current else "Qwen lead"),
            [
                *(code_ui.options() if current else []),
                option(
                    "Find evidence" if current else "New investigation",
                    "Preview before spending",
                    draft="/fanout ",
                ),
                *(
                    [
                        option(
                            "Earlier team experiments",
                            "Explicit lab mode permits model-generated edits",
                            draft="/fanout --lab --edit ",
                        )
                    ]
                    if current
                    else []
                ),
                option(
                    "Checked arithmetic",
                    "Free Python workers. Requires approval",
                    draft='/fanout --harness {"category":"verify","inputs":{"a":6,"b":11}}',
                ),
                option(
                    "Try a workflow",
                    "Free example on the selected home",
                    draft="/fanout --flow digits",
                ),
                option("Team runs", "Results and cancellations", op="team-jobs"),
                option("Project homes", "Choose who coordinates", op="projects"),
            ],
        )
    if op == "team-jobs":
        rows = await jobs(current, None if current else thread)
        options = [
            option(r["id"] + " · " + r["state"], r["home"], op="result", args=r["id"])
            for r in rows
            if "id" in r
        ]
        if not options:
            return {
                "body": "Project home unreachable." if rows else "No team runs yet."
            }
        return menu("Team runs", "Select a run to inspect it.", options)
    if op == "fanout":
        workflow = arg.startswith("--workflow ")
        arg = arg.removeprefix("--workflow ")
        serial = workflow and arg.startswith("--serial ")
        if serial:
            arg = arg.removeprefix("--serial ")
        lead = "openai" if arg.startswith("--openai ") else "local"
        question = arg.removeprefix("--openai ")
        mode = "edit" if question.startswith("--edit ") else "read"
        question = question.removeprefix("--edit ")
        if mode == "edit" and not current:
            raise ValueError("Choose a registered project with /project NAME first")
        gpu_prepare = question.startswith("--gpu-prepare ")
        question = question.removeprefix("--gpu-prepare ")
        checks = None
        if question.startswith("--checks "):
            fields = question.split(maxsplit=2)
            if len(fields) != 3 or not fields[1].isdecimal():
                raise ValueError("Use /fanout --checks N QUESTION")
            checks = int(fields[1])
            question = fields[2]
        if question.startswith("--") and not question.startswith(("--on ", "--from ")):
            raise ValueError(
                "Use /fanout [--openai] [--edit] [--gpu-prepare] [--checks N] [--on HOST[,HOST]] [--from RUN_ID] QUESTION"
            )
        previous = None
        workers = None
        if question.startswith("--on "):
            fields = question.split(maxsplit=2)
            if len(fields) != 3:
                raise ValueError("Use /fanout --on HOST[,HOST] QUESTION")
            workers = ["qwen4-" + host + "-cpu" for host in fields[1].split(",")]
            question = fields[2]
        if question.startswith("--from "):
            fields = question.split(maxsplit=2)
            if len(fields) != 3:
                raise ValueError("Use /fanout --from RUN_ID QUESTION")
            _, previous, question = fields
        if not question:
            raise ValueError("Use /fanout QUESTION")
        row = await preview(
            question=question,
            project=current,
            thread=thread,
            origin_thread=thread,
            lead=lead,
            mode=mode,
            checks=checks,
            previous=previous,
            workers=workers,
            source="native",
            warm=bool(a.get("warm")),
            gpu_prepare=gpu_prepare,
            workflow=workflow,
            serial=serial,
        )
    else:
        rid = a.get("run") or arg
        action = {"team-approve": "approve", "cancel": "cancel"}.get(op, "result")
        row = await request(await locate(rid), action, rid=rid, proof=a.get("proof"))
    rid = row["id"]
    body = summary(row)
    if row["state"] == "preview":
        spec = row["spec"]
        items = [
            option(
                "Approve this run",
                "Includes listed copies, preparation and checks. No total limit.",
                op="team-approve",
                run=rid,
                proof=row["proof"],
            )
        ]
        if spec.get("source") == "native" and not spec.get("gpu_prepare"):
            items.append(
                option(
                    "Preview without warming"
                    if spec["warm"]
                    else "Preview with warming",
                    "Get another quote without spending",
                    op="fanout",
                    args=("--lab " if current else "")
                    + ("--workflow " if spec.get("workflow") else "")
                    + ("--serial " if spec.get("serial") else "")
                    + ("--openai " if spec["lead"] == "openai" else "")
                    + ("--edit " if spec["mode"] == "edit" else "")
                    + (
                        "--checks " + str(spec["checks"]) + " "
                        if "checks" in spec
                        else ""
                    )
                    + "--on "
                    + ",".join(g["host"] for g in spec["workers"].values())
                    + " "
                    + (
                        "--from " + spec["previous"] + " "
                        if spec.get("previous")
                        else ""
                    )
                    + spec["question"],
                    warm=not spec["warm"],
                )
            )
        return menu("Review team scope", rid, items, body=body)
    if row["state"] in db.ACTIVE:
        state = db.digest(body)
        result = {"watch": rid, "last": state}
        if a.get("last") != state:
            result["body"] = body
        if op == "result":
            result.update(
                menu(
                    "Team run",
                    rid,
                    [
                        option(
                            "Cancel run",
                            "Charges for completed work remain.",
                            op="cancel",
                            args=rid,
                        )
                    ],
                )
            )
        return result
    if (
        op == "result"
        and not row.get("archived")
        and row["state"] == "completed"
        and row["spec"]["lead"] == "local"
        and row["spec"].get("project") == current
        and row["spec"]["mode"] == "read"
    ):
        return menu(
            "Saved team result",
            rid,
            [
                option(
                    "Use this saved turn again",
                    "Type a new question, then review the price.",
                    draft="/fanout --from " + rid + " ",
                )
            ],
            body=body,
        )
    return {"body": body}


def service(action):
    command = ["systemctl", "--user"]
    if action == "install":
        unit = Path.home() / ".config/systemd/user/qtree.service"
        unit.parent.mkdir(parents=True, exist_ok=True)
        text = """[Unit]
Description=qtree project coordinator

[Service]
ExecStart=%h/.local/bin/qtree service run
Restart=on-failure
RestartSec=5
UMask=0077
WorkingDirectory=%h
Environment=PATH=%h/.local/bin:/usr/local/bin:/usr/bin:/bin

[Install]
WantedBy=default.target
"""
        if (
            unit.exists()
            and "Description=qtree project coordinator" not in unit.read_text()
        ):
            raise ValueError("Existing unit belongs to a different service")
        unit.write_text(text)
        subprocess.run(command + ["daemon-reload"], check=True)
        subprocess.run(command + ["enable", "--now", "qtree.service"], check=True)
    elif action in ("status", "stop", "restart"):
        subprocess.run(command + [action, "qtree.service"], check=True)
    else:
        db.listing(True)
        with (db.ROOT / "leader.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            import team_workflows

            asyncio.run(team_workflows.service(action == "once"))


def parser():
    p = argparse.ArgumentParser(prog="qtree", description=__doc__)
    commands = p.add_subparsers(dest="op", required=True)
    for name in (
        "projects",
        "writer",
        "reconcile",
        "project",
        "team",
        "jobs",
        "fanout",
        "approve",
        "cancel",
        "result",
        "feedback",
        "service",
        "mcp",
    ):
        c = commands.add_parser(name)
        c.add_argument("--json", action="store_true")
        if name == "writer":
            sub = c.add_subparsers(dest="action", required=True)
            for action in ("join", "leave", "install", "run", "once", "status"):
                subcmd = sub.add_parser(action)
                if action in ("install", "run"):
                    subcmd.add_argument("--slots", type=int, default=1)
                if action in ("join", "leave"):
                    subcmd.add_argument("project")
        if name == "project":
            sub = c.add_subparsers(dest="action", required=True)
            add = sub.add_parser("add")
            add.add_argument("name")
            add.add_argument("--repo", required=True)
            add.add_argument("--path", action="append", required=True)
            add.add_argument("--test", action="append", default=[])
            add.add_argument("--remote")
            add.add_argument("--branch")
            add.add_argument("--writer", action="append", choices=sorted(FLEET.clients))
            add.add_argument(
                "--part-test", action="append", default=[], metavar="PATH=COMMAND"
            )
            for action in ("move-plan", "pack", "restore", "activate"):
                manage = sub.add_parser(action)
                manage.add_argument("name")
                if action in ("pack", "restore"):
                    manage.add_argument("directory")
                if action == "restore":
                    manage.add_argument("--repo", required=True)
                    manage.add_argument("--digest", required=True)
            link = sub.add_parser("link")
            link.add_argument("name")
            link.add_argument("host", choices=sorted(FLEET.clients))
        if name == "jobs":
            c.add_argument("--project")
        if name == "service":
            c.add_argument(
                "action",
                choices=["install", "run", "once", "restart", "stop", "status"],
            )
        if name == "fanout":
            c.add_argument("question")
            c.add_argument("--workflow", action="store_true")
            c.add_argument("--serial", action="store_true")
            c.add_argument("--thread")
            c.add_argument("--from", dest="previous")
            c.add_argument("--project")
            c.add_argument("--lead", default="local", choices=["local", "openai"])
            c.add_argument(
                "--mode", default="read", choices=["read", "edit", "publish"]
            )
            c.add_argument("--excerpt", default="")
            c.add_argument("--gpu")
            c.add_argument("--cpu", dest="workers", action="append")
            c.add_argument("--helper", dest="helpers", action="append")
            c.add_argument("--warm", action="store_true")
            c.add_argument("--gpu-prepare", action="store_true")
            c.add_argument("--no-copy", dest="copies", action="store_false")
            c.add_argument("--expect")
            c.add_argument("--checks", type=int)
        if name in ("approve", "result", "cancel", "feedback", "reconcile"):
            c.add_argument("rid")
        if name == "approve":
            c.add_argument("proof")
        if name == "feedback":
            c.add_argument("step")
            c.add_argument("verdict", choices=["useful", "incorrect"])
    return p


async def cli(op, **data):
    if op == "team":
        return {"home": db.HOME, "projects": projects(), "quality": db.scores()}
    if op == "reconcile":
        import team_queue

        return team_queue.reconcile(data["rid"])
    if op == "projects":
        return projects()
    if op == "project":
        name = project_name(data["name"])
        if data["action"] not in ("add", "link"):
            import team_move

            return team_move.command(**data)
        if data["action"] == "link":
            if (
                name in db.all_items("project")
                or name not in (await request(data["host"], "describe"))["projects"]
            ):
                raise ValueError(
                    "Missing remote project or a conflicting local project"
                )
            old = db.get("link", name)
            db.put("link", name, data["host"])
            if old and old != data["host"]:
                with db.database() as con:
                    con.execute(
                        "DELETE FROM registry WHERE kind='route' AND data=?",
                        (json.dumps(old),),
                    )
                if db.get("subscription", name):
                    db.put("subscription", name, None)
        else:
            import team_git

            policy = team_git.policy(
                data["repo"],
                data["path"],
                [shlex.split(t) for t in data["test"]],
                data["remote"],
                data["branch"],
            )
            if data["writer"]:
                import team_exchange
                import team_queue

                writers = data["writer"]
                if len(set(writers)) != len(writers) or len(writers) < 1:
                    raise ValueError("Choose each enrolled writer once")
                for writer in writers:
                    access.ssh(writer)
                parts = {}
                for item in data["part_test"]:
                    path, sep, command = item.partition("=")
                    argv = shlex.split(command)
                    if (
                        not sep
                        or path not in policy["paths"]
                        or not argv
                        or not argv[0]
                    ):
                        raise ValueError(
                            "Use --part-test PATH=COMMAND for a registered file"
                        )
                    parts.setdefault(path, []).append(argv)
                policy.update(
                    writers=writers, parts=parts, exchange=team_exchange.endpoint(name)
                )
                team_exchange.check_base(
                    team_queue.profile(name, team_git.snapshot(policy, "edit"))
                )
            elif data["part_test"]:
                raise ValueError("Part checks need enrolled writers")
            team_git.snapshot(policy, "read")
            db.put("project", name, policy)
        return projects()
    if op == "jobs":
        return await jobs(**data)
    if op == "fanout":
        return await preview(**data)
    return await request(await locate(data["rid"]), op, **data)


def main():
    os.umask(0o077)
    command = sys.argv[1]
    if command in ("_team", "_team-ui", "_gate"):
        try:
            data = json.loads(sys.stdin.buffer.read(1_048_577))
            if command == "_gate":
                peer = os.environ.get("QTREE_PEER")
                if peer not in FLEET.clients or data.get("op") not in (
                    "activity",
                    "desk-server",
                    "desk-move",
                    "desk-copy",
                    "desk-ticket",
                    "describe",
                    "exists",
                    "flow",
                    "preview",
                    "jobs",
                    "result",
                    "approve",
                    "cancel",
                    "feedback",
                    "assignment",
                    "profile",
                    "start",
                    "proposal",
                    "pull",
                    "heartbeat",
                    "return",
                ):
                    raise ValueError("Unauthorized fleet operation")
                if data["op"] == "assignment" and data["data"].get("origin") != peer:
                    raise ValueError("Wrong sender")
                if data["op"] in (
                    "profile",
                    "pull",
                    "start",
                    "heartbeat",
                    "proposal",
                    "return",
                ):
                    data["data"]["writer"] = peer
            response = (
                asyncio.run(ui(data))
                if command == "_team-ui"
                else {"ok": asyncio.run(local(data))}
            )
        except Exception as exc:  # noqa: BLE001 - JSON boundary, always reply to the client.
            response = {"error": str(exc)[:320] or "Team request failed"}
        print(json.dumps(response))
        return
    args = vars(parser().parse_args())
    machine = args.pop("json")
    if command == "writer":
        import team_writer

        return team_writer.command(argparse.Namespace(**args))
    if command == "service":
        return service(args["action"])
    if command == "mcp":
        import team_mcp

        return team_mcp.serve()
    if command == "result" and not args["rid"].startswith("run-"):
        os.execv(
            sys.executable,
            [
                sys.executable,
                str(Path(__file__).with_name("portable.py")),
                *sys.argv[1:],
            ],
        )
    row = asyncio.run(cli(**args))
    if command == "jobs" and not args["project"]:
        import assignments

        row += assignments.recent()
    if machine or not isinstance(row, dict) or "work" not in row:
        print(json.dumps(row, indent=None if machine else 2))
    else:
        print(summary(row))
        if row["state"] == "preview":
            print("qtree approve", row["id"], row["proof"])


if __name__ == "__main__":
    try:
        main()
    except (
        OSError,
        RuntimeError,
        ValueError,
        LookupError,
        TimeoutError,
        subprocess.SubprocessError,
    ) as exc:
        sys.exit(str(exc) or "Team operation timed out. Check qtree jobs.")
