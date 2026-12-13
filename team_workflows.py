"""Home service and enrolled-client interface for approved v1 definitions."""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from pathlib import Path

import team_store as db
from qtree_flow import Action, Busy, Engine, Journal, Worker, load, webos
from qtree_flow.policies import canonical, digest
from qtree_flow.spec import RUN, document, name

ROOT = Path(__file__).resolve().parent
CONTROLS = ("approve", "pause", "resume", "cancel", "limit", "signal")


def directory():
    return db.ROOT / "workflows"


def template(key):
    name(key)
    for folder in (Path.home() / ".config/qtree/templates", ROOT / "examples/flows"):
        path = folder / (key + ".json")
        if path.is_file() and not path.is_symlink():
            return load(path)
    raise ValueError("Unknown home template")


def engine(definition, simulated=False):
    uses, _ = document(definition)
    pool = [Worker("local", 4)]
    actions = {}
    if "generate" in uses:
        if simulated:
            pool.append(Worker("sample", 4, processor="gpu", capabilities=("webos",)))
            actions["generate"] = Action(
                lambda *_: None,
                "webos",
                webos.ceiling,
                bounded=True,
                simulated=lambda call, data: data["prompt"],
                description="Simulation echo, no inference",
            )
        else:
            q = webos.launcher()
            actions["generate"] = webos.action(q)
            pool += webos.discover(q)
    return Engine(directory(), workers=pool, actions=actions)


def brief(j, rid):
    r = j.run(rid)
    fields = (
        "rid",
        "state",
        "reason",
        "proof",
        "parent",
        "definition",
        "project",
        "created",
        "updated",
        "charged",
        "reserved",
        "budget",
        "remaining_cc",
        "concurrency",
        "frozen",
        "result",
    )
    out = {k: r[k] for k in fields}
    if r["state"] == "paused" and r["requested"] == "pause" and not r["reason"]:
        out["reason"] = "pause"
    out.update(
        name=r["spec"]["name"],
        version=r["spec"]["version"],
        simulation=r["scope"]["simulate"],
    )
    if (r["scope"].get("context") or {}).get("code"):
        from qtree_code import flow, service

        if r["state"] == "preview":
            out["scope"] = r["scope"]
        out["code"] = flow.summary(j, r)
        out["confirmation"] = service.review_key(r, out["code"])
    if (r["scope"].get("context") or {}).get("harness"):
        from qtree_harness.core import summary

        out["harness"] = summary(j, rid)
    out["tasks"] = dict(
        j.db.execute(
            "SELECT state,count(*) FROM nodes WHERE rid=? GROUP BY state", (rid,)
        )
    )
    out["attempts"] = dict(
        j.db.execute(
            "SELECT state,count(*) FROM attempts WHERE rid=? GROUP BY state", (rid,)
        )
    )
    out["workers"] = dict(
        j.db.execute(
            "SELECT worker,count(*) FROM attempts WHERE rid=? GROUP BY worker", (rid,)
        )
    )
    out["usage"] = {}
    for row in j.db.execute(
        "SELECT body FROM receipts WHERE attempt IN (SELECT id FROM attempts WHERE rid=?)",
        (rid,),
    ):
        receipt = json.loads(row[0])
        for key in (
            "resident",
            "local_disk",
            "host_ram",
            "evaluated",
            "accepted",
            "transfer_bytes",
            "storage_bytes",
            "gpu_preparation",
        ):
            if key in receipt:
                out["usage"][key] = out["usage"].get(key, 0) + receipt[key]
    out["groups"] = []
    for group in j.db.execute(
        """SELECT d.path,d.body,a.body AS verdict,
        (SELECT count(*) FROM nodes n WHERE n.rid=d.rid AND n.parent=d.path AND n.record IS NOT NULL) AS finished
        FROM decisions d LEFT JOIN decisions a ON a.rid=d.rid AND a.path=d.path AND a.kind='accept'
        WHERE d.rid=? AND d.kind='group' ORDER BY d.seq""",
        (rid,),
    ):
        out["groups"].append(
            dict(
                path=group["path"],
                **json.loads(group["body"]),
                finished=group["finished"],
                verdict=json.loads(group["verdict"]) if group["verdict"] else None,
            )
        )
    if r["state"] == "paused" and (r["reason"] or "").startswith("signal:"):
        request = j.db.execute(
            """SELECT n.op,d.body FROM decisions d JOIN nodes n USING(rid,path)
        WHERE d.rid=? AND d.kind='waiting' AND json_extract(d.body,'$.key')=? ORDER BY d.seq DESC LIMIT 1""",
            (rid, r["reason"][7:]),
        ).fetchone()
        if request:
            out["waiting"] = dict(op=request["op"], **json.loads(request["body"]))
    return out


def dispatch(
    action,
    *,
    rid=None,
    project=None,
    definition=None,
    registered=None,
    params=None,
    workers=None,
    limit=None,
    proof=None,
    path=None,
    key=None,
    value=None,
    remote=False,
    simulation=False,
    live=False,
    harness=None,
    code=None,
):
    if remote and not project:
        raise ValueError("Select a registered project on the remote home")
    if project and not db.get("project", project):
        raise ValueError("Unknown project on this home")
    if (
        project
        and db.get("frozen", project)
        and action not in ("list", "inspect", "status")
    ):
        raise ValueError("This project is frozen")
    if action == "code-info":
        from qtree_code.desk import project_info

        return project_info(project)
    if action == "code-starter":
        from qtree_code.starter import offer

        return offer(directory(), project, key=key)
    if action == "code-map":
        from qtree_code.service import map_query

        return map_query(directory(), project, rid, params)
    if action in ("preview", "plan") and code is not None:
        from qtree_code.flow import plan

        row = plan(directory(), project, code, rid=rid, save=action == "preview")
        if action == "plan":
            return row
        with Journal(directory()) as j:
            return {**brief(j, row["rid"]), "scope": row["scope"]}
    if action == "catalog":
        from qtree_harness.service import catalog

        return {k: catalog(directory(), k)[1] for k in ("qualified", "production")}
    if action in ("preview", "plan") and harness is not None:
        from qtree_harness.service import plan

        row = plan(directory(), harness, project, rid, action == "preview")
        if "rid" not in row:
            return row
        with Journal(directory()) as j:
            return {
                **brief(j, row["rid"]),
                **{k: row[k] for k in ("inputs", "spec", "scope")},
            }
    if action in ("preview", "plan"):
        if registered:
            definition = template(registered)
        elif remote:
            raise ValueError("Select an installed template for remote execution")
        if params is not None and not isinstance(params, dict):
            raise ValueError("Parameters must be a JSON object")
        if workers is not None and (
            not isinstance(workers, list)
            or not all(isinstance(w, str) for w in workers)
        ):
            raise ValueError("Invalid worker list")
        if type(simulation) is not bool:
            raise ValueError("Expected simulation flag")
        with engine(definition, simulation) as e:
            p = e.plan(
                definition,
                params,
                workers=workers,
                limit=limit,
                simulate=simulation,
                context={"service": 0 if simulation else 1},
            )
            if action == "plan":
                return p
            row = e.j.create(**p, project=project, rid=rid)
            return {**brief(e.j, row["rid"]), **p}
    with Journal(directory()) as j:
        if action == "list":
            return [
                brief(j, row[0])
                for row in j.db.execute(
                    "SELECT rid FROM runs WHERE project IS ? ORDER BY created DESC LIMIT 100",
                    (project,),
                )
            ]
        if action == "explain":
            from qtree_harness.replay import replay_selection

            record = j.read_artifact(key)
            if (
                not isinstance(record, dict)
                or record.keys() != {"project", "context", "inputs", "inventory"}
                or record["project"] != project
                or not isinstance(record["context"], dict)
                or not record["context"].get("harness")
            ):
                raise ValueError("Unknown selection")
            replay_selection(record["context"], record["inputs"], record["inventory"])
            return record
        if not rid or not RUN.fullmatch(rid):
            raise ValueError("Expected workflow ID")
        r = j.run(rid)
        if project and r["project"] != project:
            raise ValueError("Wrong project")
        if action == "code-batch":
            from qtree_code import flow, packets

            ctx = r["scope"]["context"] or {}
            if (
                r["state"] not in ("running", "queued", "paused", "completed")
                or ctx.get("code") != flow.VERSION
            ):
                raise ValueError("Use an approved project workflow")
            m, _, _ = flow.context_files(ctx)
            result = packets.followup(ctx, m, params)
            with j.tx():
                for batch in ("mcp-one", "mcp-two"):
                    if not j.decision(rid, "root", batch):
                        data = {"queries": params, "hash": digest(result)}
                        seq = j.event(rid, "root", batch, **data)
                        j.db.execute(
                            "INSERT INTO decisions VALUES(?,?,?,?,?)",
                            (rid, "root", batch, canonical(data), seq),
                        )
                        return result
            raise ValueError("Map query allowance exhausted")
        if action == "replay" and (r["scope"].get("context") or {}).get("code"):
            from qtree_code.flow import replay

            return replay(j, r)
        if action == "replay":
            from qtree_harness.replay import replay

            return replay(j, rid)
        if action == "audit":
            from qtree_flow.audit import audit

            return audit(j, rid, usage=webos.launcher().turn_usage if live else None)
        if action == "inspect":
            return j.inspect(rid, path=path)
        if action == "status":
            return brief(j, rid)
        if action not in CONTROLS:
            raise ValueError("Unknown workflow action")
        if r["parent"]:
            raise ValueError("Control the parent team run " + r["parent"])
        ctx = r["scope"].get("context") or {}
        if ctx.get("code") and ctx.get("service") == 1:
            from qtree_code.service import check_control

            check_control(j, r, action, key, value, proof)
        elif ctx.get("harness") and ctx.get("service") == 1:
            if action == "signal":
                from qtree_harness.core import check_signal

                check_signal(r, key, value)
        elif ctx != {"service": 1} and not r["scope"]["simulate"]:
            raise ValueError("Use the owning application")
        if r["project"] and db.get("frozen", r["project"]):
            raise ValueError("This project is frozen")
        j.control(rid, action, proof=proof, key=key, value=value)
        return brief(j, rid)


async def coordinate(rid):
    with Journal(directory()) as j:
        row = j.run(rid)
    try:
        e = await asyncio.to_thread(engine_config, row)
        with Engine(directory(), **e) as obj:
            return await obj.run(rid)
    except Busy:
        return None
    except (OSError, RuntimeError, ValueError) as ex:
        with Journal(directory()) as j:
            try:
                with j.claim(rid) as owner:
                    j.state(
                        rid,
                        owner,
                        "paused",
                        reason="Service error: " + type(ex).__name__,
                    )
            except Busy:
                pass


def engine_config(row):
    # Discover resources off the coordinator loop. SQLite handles stay on their owning thread.
    ctx = row["scope"].get("context") or {}
    if ctx.get("code"):
        from qtree_code.flow import config

        return config(ctx)
    if ctx.get("harness"):
        from qtree_harness.service import config

        return config(directory(), ctx)
    with engine(row["spec"], row["scope"]["simulate"]) as obj:
        return dict(actions=obj.actions, workers=list(obj.workers.values()))


def pending():
    if not (directory() / "workflows.sqlite").exists():
        return []
    with Journal(directory()) as j:
        return [
            r[0]
            for r in j.db.execute("""WITH ready AS (
              SELECT rid,priority,created,row_number() OVER (
              PARTITION BY project ORDER BY priority DESC,created) AS position
              FROM runs WHERE state IN ('queued','running','settling') AND frozen=0 AND parent IS NULL
                AND json_extract(scope,'$.context.service')=1)
              SELECT rid FROM ready ORDER BY position,priority DESC,created LIMIT 16""")
        ]


async def service(once=False):
    import team_engine

    async def teams():
        for row in db.listing(True):
            await team_engine.process(row["id"])
            if db.read(row["id"])["state"] == "settling":
                break

    active = {}
    upkeep = 0
    try:
        while True:
            for rid, task in list(active.items()):
                if task.done():
                    task.result()
                    del active[rid]
            if (
                not once
                and "desk" not in active
                and asyncio.get_running_loop().time() >= upkeep
            ):
                from qtree_code import placement

                active["desk"] = asyncio.create_task(placement.maintenance())
                upkeep = asyncio.get_running_loop().time() + 10
            if "teams" not in active:
                active["teams"] = asyncio.create_task(teams())
            for rid in pending():
                if rid not in active:
                    active[rid] = asyncio.create_task(coordinate(rid))
            if once:
                await asyncio.gather(*active.values())
                break
            await asyncio.sleep(1)
    finally:
        for task in active.values():
            task.cancel()
        await asyncio.gather(*active.values(), return_exceptions=True)


async def call(**d):
    import team

    host = team.home(d.get("project"))
    if host == db.HOME:
        return dispatch(**d)
    return await team.request(host, "flow", **d)


def ui_text(row):
    if row.get("code", {}).get("starter"):
        from qtree_code.ui import starter_text

        return starter_text(row)
    lines = [
        f"{row['rid']} · {row['name']} v{row['version']} · {row['state']}",
        f"{row['charged']:,} CC settled · {row['reserved']:,} reserved · "
        + (
            "no total limit"
            if row["budget"] is None
            else f"{row['remaining_cc']:,} CC left"
        ),
        "Concurrency " + str(row["concurrency"]) + " · " + canonical(row["attempts"]),
    ]
    for group in row.get("groups", [])[-6:]:
        decision = group.get("verdict")
        result = (
            "waiting"
            if not decision
            else "accepted"
            if decision["accepted"]
            else "rejected"
        )
        lines.append(
            f"{group['path']} · {group['finished']}/{group['total']} finished · {canonical(group['policy'])} · {result}"
        )
    if row.get("waiting"):
        lines.append(row["waiting"]["message"])
    if row.get("simulation"):
        lines.append("Simulation only")
    if row.get("reason"):
        lines.append(row["reason"])
    if row.get("parent"):
        lines.append("Team run " + row["parent"])
    if "code" in row:
        from qtree_code.ui import describe

        return describe(row, lines)
    if "harness" in row:
        h = row["harness"]
        lines.append(f"{h['workflow']} · {h['backend']}")
        finding = h["finding"]
        if row["state"] != "preview":
            if h["status"] == "verified":
                lines.append("Verified answer  " + canonical(h["value"])[:1000])
            else:
                lines.append("Decision  " + h["status"])
        if finding:
            lines.append(f"Required matching answers  {finding['agreement']}")
            for e in finding["evaluations"]:
                lines.append(
                    f"{e['worker']} · {e['reason']} · " + canonical(e.get("checks", {}))
                )
            if h["status"] != "verified" and finding["value"] is not None:
                lines.append("Awaiting approval  " + canonical(finding["value"])[:1000])
        if "scope" in row:
            ctx = row["scope"]["context"]
            recipe = ctx["registry"][h["workflow"]]
            lines.extend(
                [
                    "Inputs " + canonical(row["inputs"]),
                    "Checks " + canonical(recipe["stages"]),
                    "Execution "
                    + canonical(
                        {
                            k: v
                            for k, v in recipe["execution"].items()
                            if not k.endswith("_cc")
                        }
                    ),
                    "Per request limit "
                    + str(min(row["budget"], recipe["execution"]["max_cc"]))
                    + " CC",
                    "Recovery " + canonical(recipe["recovery"]),
                    "Placement " + canonical(ctx["order"]),
                    "Maximum " + str(row["scope"]["costs"]["upper_cc"]) + " CC",
                    "Rates " + canonical(row["scope"]["costs"]["rates"]),
                ]
            )
        return "\n".join(lines)
    if row.get("result"):
        lines.append(canonical(row["result"]["value"])[:2000])
    if "scope" in row:
        lines.extend(
            [
                "Upper CC bound " + str(row["scope"]["costs"]["upper_cc"]),
                "Eligible workers " + canonical(row["scope"]["eligible"]),
                "Inputs " + canonical(row["inputs"]),
                "Definition " + canonical(row["spec"]),
            ]
        )
        for w in row["scope"]["workers"]:
            if w["price"]:
                lines.append(w["id"] + " CC per 1,000 tokens " + canonical(w["price"]))
    return "\n".join(lines)


async def ui(a, project):
    from team import menu, option

    arg = a.get("args", "").strip()
    op = a["op"]
    if op == "fanout":
        if arg.startswith("--harness "):
            from qtree_harness.registry import strict_json

            job = strict_json(arg.split(maxsplit=1)[1])
            row = await call(action="preview", harness=job, project=project)
            if row.get("state") in ("human", "ineligible"):
                return menu(
                    "Choose workflow",
                    row["state"],
                    [
                        option(
                            k,
                            "Review before approving",
                            draft="/fanout --harness "
                            + canonical(dict(job, workflow=k)),
                        )
                        for k in row["selection"]["choices"]
                    ],
                    body="Selection "
                    + row["record"]
                    + "\n"
                    + canonical(row["selection"]["options"])[:3000],
                )
            return menu(
                "Review checked workflow",
                row["rid"],
                [
                    option(
                        "Approve workflow",
                        "Run on the project home",
                        op="team-flow-approve",
                        run=row["rid"],
                        proof=row["proof"],
                    )
                ],
                body=ui_text(row),
            )
        fields = arg.split(maxsplit=2)
        if len(fields) < 2:
            raise ValueError("Use /fanout --flow NAME [JSON]")
        row = await call(
            action="preview",
            registered=fields[1],
            params=json.loads(fields[2]) if len(fields) > 2 else {},
            project=project,
        )
        return menu(
            "Review workflow",
            row["rid"],
            [
                option(
                    "Approve workflow",
                    "Run on the project home",
                    op="team-flow-approve",
                    run=row["rid"],
                    proof=row["proof"],
                )
            ],
            body=ui_text(row),
        )
    rid = a.get("run") or arg
    action = {
        "team-flow-approve": "approve",
        "cancel": "cancel",
        "team-flow-resume": "resume",
        "team-flow-pause": "pause",
        "team-flow-signal": "signal",
    }.get(op, "status")
    row = await call(
        action=action,
        project=project,
        rid=rid,
        proof=a.get("proof"),
        key=a.get("key"),
        value=a.get("value"),
    )
    if (
        op == "result"
        and row["state"] == "preview"
        and row.get("code", {}).get("supervised")
    ):
        from qtree_code.ui import approval

        return approval(row)
    if op == "result" and "code" in row and row["state"] in ("completed", "failed"):
        from qtree_code.ui import completed

        return completed(row)
    text = ui_text(row)
    view = {"body": text}
    if row["state"] in db.ACTIVE:
        view = dict(watch=rid, last=digest(text))
        if view["last"] != a.get("last"):
            view["body"] = text
    if "code" in row and row.get("confirmation") and row["state"] == "paused":
        buttons = [
            option(
                label,
                row["waiting"]["key"],
                op="team-flow-signal",
                run=rid,
                key=row["waiting"]["key"],
                value=choice,
                proof=row["confirmation"],
            )
            for label, choice in (("Approve", True), ("Decline", False))
        ]
        if row["reason"] == "signal:planChoice":
            buttons[0]["label"] = "Use plan A"
            buttons[1]["label"] = "Use plan B"
            buttons.append(
                option("Cancel", "Leave both plans unexecuted", op="cancel", args=rid)
            )
        return menu("Review decision", rid, buttons, body=text)
    if not row["parent"] and op == "result" and row["state"] in (*db.ACTIVE, "paused"):
        paused = row["state"] == "paused"
        buttons = [
            option("Cancel", "Account for completed work", op="cancel", args=rid)
        ]
        if paused and "harness" in row and row.get("waiting", {}).get("op") == "pause":
            buttons.append(
                option(
                    "Acknowledge",
                    "Close without accepting",
                    op="team-flow-signal",
                    run=rid,
                    key=row["reason"][7:],
                    value=True,
                )
            )
        elif paused and row.get("waiting", {}).get("op") == "approve":
            key = row["reason"][7:]
            for label, v in (("Approve", True), ("Decline", False)):
                buttons.append(
                    option(
                        label,
                        key,
                        op="team-flow-signal",
                        run=rid,
                        key=key,
                        value=v,
                        proof=row.get("confirmation"),
                    )
                )
        else:
            buttons.append(
                option(
                    "Resume" if paused else "Pause",
                    "Keep receipts",
                    op="team-flow-resume" if paused else "team-flow-pause",
                    run=rid,
                )
            )
        view.update(menu("Workflow", rid, buttons))
    return view


def main():
    p = argparse.ArgumentParser(prog="qtree flow")
    p.add_argument("--project")
    sub = p.add_subparsers(dest="action", required=True)
    for action in (
        "plan",
        "preview",
        "simulate",
        "status",
        "inspect",
        "audit",
        "list",
        *CONTROLS,
    ):
        cmd = sub.add_parser(action)
        if action in ("plan", "preview", "simulate"):
            group = cmd.add_mutually_exclusive_group(required=True)
            group.add_argument("--file", type=Path)
            group.add_argument("--template", dest="registered")
            cmd.add_argument("--params", type=json.loads)
            cmd.add_argument("--workers", nargs="+")
            cmd.add_argument("--limit", type=int)
        elif action != "list":
            cmd.add_argument("rid")
            if action == "inspect":
                cmd.add_argument("--path")
            if action == "audit":
                cmd.add_argument("--live", action="store_true")
            if action == "approve":
                cmd.add_argument("proof")
            if action == "limit":
                cmd.add_argument("value", type=int)
            if action == "signal":
                cmd.add_argument("key")
                cmd.add_argument("value", type=json.loads)
    args = vars(p.parse_args())
    if path := args.pop("file", None):
        args["definition"] = load(path)

    async def client():
        if args["action"] == "simulate":
            if args["project"]:
                raise ValueError("Simulation runs locally")
            args.update(action="preview", simulation=True)
            row = await call(**args)
            dispatch("approve", rid=row["rid"], proof=row["proof"])
            await coordinate(row["rid"])
            return dispatch("inspect", rid=row["rid"])
        return await call(**args)

    try:
        print(json.dumps(asyncio.run(client()), ensure_ascii=False))
    except (ValueError, KeyError, RuntimeError, OSError) as ex:
        sys.exit(str(ex))


if __name__ == "__main__":
    main()
