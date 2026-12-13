"""Qcodex /team navigation and explicit previews."""

import shlex

from qtree_flow.policies import canonical

from . import service

JOBS = {
    "fix": "Fix bug",
    "build": "Build feature",
    "research": "Research",
    "review": "Review changes",
}
VIEWS = {
    "files": "Files",
    "symbols": "Symbols",
    "calls": "Calls",
    "imports": "Dependencies",
    "tests": "Tests",
    "coverage": "Measured coverage",
    "changes": "Git changes",
    "history": "Git history",
    "issues": "Unresolved links",
}


def options():
    from team import option

    return [
        option("Explore code", "Tree, symbols and evidence", op="team-code-map"),
        option(
            "Review exact edits",
            "Check a lead's proposed edits before running",
            op="team-code-inbox",
        ),
        option(
            "Lab · Plan and build",
            "Explicitly allow local planning and writing",
            draft="/fanout --lab --build --auto ",
        ),
        *[
            option(
                label,
                "Review supplied edits"
                if job in ("build", "fix")
                else "Select lines from supplied evidence only",
                draft=f"/fanout --{job} ",
            )
            for job, label in JOBS.items()
        ],
        option(
            "Workflow history",
            "Review branches, confirmations and results",
            op="team-code-history",
        ),
    ]


async def guided(project):
    """Keep first-time choices short on projects with a registered example."""
    from team import menu, option

    try:
        item = await service.request(project, "code-starter")
    except (ValueError, RuntimeError, OSError):
        # Older homes know how to list pending edits, but lack this optional view.
        # Preserve the switcher and inbox. Actual preview errors must propagate.
        return None
    if not item:
        return None
    title = item["title"]
    state = item["state"]
    if state == "ready":
        label = title
        detail = f"Preview {item['path']} · {item['old']} → {item['new']} · 0 CC"
    else:
        label = {
            "preview": "Review preview",
            "completed": "View result",
        }.get(state, "Check progress")
        detail = f"{title} · {state}"
    return menu(
        project + " · " + item["home"],
        "Review a change before running it. Your original files stay in place.",
        [
            option(label, detail, op="team-code-starter", key=item["key"]),
            option(
                "View files",
                "Read the original project",
                op="team-code-query",
                kind="files",
            ),
            option("Job history", "Check your results", op="team-code-history"),
            option("All team tools", "Other jobs and settings", op="team-all"),
        ],
    )


def starter_text(row):
    v = row["code"]
    result = v.get("result") or {}
    edit = v["edits"][0]
    lines = [
        f"{row['project']} · {v['brief']} · {row['state']}",
        f"{edit['path']}   {canonical(edit['old'])} → {canonical(edit['new'])}",
        "0 CC · No model calls · Your original file stays unchanged.",
    ]
    if row["state"] == "preview":
        lines.append(
            "After approval, qtree tests the original and checks a separate branch."
        )
        lines.extend(p["goal"] for p in v["requirements"])
        commands = v["checks"] + [
            cmd for p in v["requirements"] for cmd in p.get("checks", [])
        ]
        lines.extend(
            "Test  " + cmd for cmd in dict.fromkeys(shlex.join(c) for c in commands)
        )
    elif result.get("status") == "verified":
        checks = result.get("suite", []) + [
            report for part in result["requirements"] for report in part["reports"]
        ]
        lines.append(
            f"Verified · {sum(bool(c['passed']) for c in checks)} of {len(checks)} checks passed"
        )
        lines.append("Tested branch  " + result["branch"])
        lines.append("Commit  " + result["commit"])
    elif result.get("reason") or row.get("reason"):
        lines.append(str(result.get("reason") or row["reason"]))
    lines.append("Job  " + row["rid"])
    return "\n".join(lines)


def describe(row, lines):
    v = row["code"]
    lines.extend(
        [
            v["brief"],
            "Base "
            + v["base"]
            + (" compared with " + v["compare"] if v["compare"] else ""),
            "Stage " + v.get("stage", "preview"),
            "Workers " + ", ".join(v["workers"]),
        ]
    )
    if v.get("supervised"):
        lines.append("Supervised · qtree owns scheduling and checks")
        if v.get("installation"):
            spec = v["installation"]
            lines.extend(
                [
                    "Separate installation · " + spec["host"],
                    spec["destination"],
                    "From " + spec["run"],
                    "Commit " + spec["commit"],
                    "Current " + str(spec["previous"] or "empty"),
                    "Artifact " + spec["artifact"]["sha256"],
                    canonical(spec["artifact"]["files"]),
                ]
            )
            lines.extend(
                "Passed · " + canonical(c["command"])
                for c in spec["artifact"]["checks"]
            )
        elif v.get("edits"):
            lines.append(
                "Exact lead edits · no inference · tested local branch only · 0 CC"
            )
            for e in v["edits"]:
                lines.extend(
                    [e["path"], "- " + canonical(e["old"]), "+ " + canonical(e["new"])]
                )
            if v.get("bundle"):
                lines.append(
                    "Test bundle · separate install approval · "
                    + canonical(v["bundle"])
                )
        else:
            lines.append(
                "Read only · one selection from supplied lines · no generated claims"
            )
            if row["state"] == "preview":
                lines.extend(canonical(c) for c in v["catalog"])
        if row["state"] == "preview":
            lines.append("Checks " + canonical(v["checks"]))
            for part in v["requirements"]:
                lines.append(canonical(part))
            lines.append(
                "Maximum "
                + str(row["budget"])
                + " CC · rates "
                + canonical(row["scope"]["costs"]["rates"])
            )
        result = v.get("result") or {}
        for c in result.get("citations", []):
            lines.append(f"{c['path']}:{c['line']}  {c['quote']}")
        if result.get("artifact"):
            lines.append("Artifact " + result["artifact"]["sha256"])
    if v.get("members"):
        return describe_build(row, v, lines)
    if row["state"] == "preview" and not v.get("supervised"):
        lines.extend(
            [
                "Opt-in project workflow · branch only · no merge or push",
                "Approved sources " + ", ".join(v["read"]),
                "Write scope " + (", ".join(v["paths"]) or "read only"),
                "Full checks " + canonical(v["checks"]),
                (
                    "Reproduce first · choose one function · up to two plans and two edits with bounded reads."
                    if v.get("investigate")
                    else "Up to two attempts per part, each with at most two read batches."
                ),
                "Limit per call "
                + str(v["per_request"])
                + " CC · run maximum "
                + str(row["scope"]["costs"]["upper_cc"])
                + " CC",
                "Rates per 1,000 tokens " + canonical(row["scope"]["costs"]["rates"]),
            ]
        )
        for worker, binding in v["parents"].items():
            lines.append(
                worker
                + " · prepared "
                + (", ".join(binding["paths"]) if binding else "instructions only")
            )
        if v["openai"]:
            lines.append(
                "OpenAI " + v["codex"][0] + " · separate review required before sending"
            )
    if (row["state"] == "preview" and not v.get("supervised")) or row.get(
        "reason"
    ) == "signal:examplesApproval":
        for p in v["requirements"]:
            lines.append((p["path"] + " · " if "path" in p else "") + p["goal"])
            for x in p.get("examples", []):
                lines.append(
                    "  "
                    + p.get("target", "")
                    + " "
                    + canonical(x["args"])
                    + " "
                    + canonical(x.get("kwargs", {}))
                    + " → "
                    + canonical(x["expected"])
                )
            if p.get("required"):
                lines.append("  Required text " + canonical(p["required"]))
            if p.get("checks"):
                lines.append("  " + canonical(p["checks"]))
    if v.get("sharing"):
        lines.extend(
            [
                "OpenAI " + v["codex"][0] + " · exact project request",
                v["sharing"]["prompt"],
                "Request digest " + v["sharing"]["hash"],
            ]
        )
    if v.get("diagnosis"):
        d = v["diagnosis"]
        lines.extend(
            [
                f"Selected {d['path']} · {d['function']} · line {d['line']}",
                "Initial hypothesis · " + d["cause"],
                "Alternative · " + d["alternative"],
                "Initial proposal · " + d["change"],
            ]
        )
        for reason in v.get("rejections", []):
            lines.append("Rejected attempt · " + reason)
    result = v.get("result")
    if isinstance(result, dict):
        lines.append("Decision · " + result.get("status", "not verified"))
        if result.get("branch"):
            lines.extend([result["branch"], result["commit"]])
        if "baseline" in result:
            for b in result["baseline"]:
                if "path" in b:
                    lines.append(
                        b["path"]
                        + (
                            " · failed before"
                            if any(x["reproduced"] for x in b["results"])
                            else " · unchanged"
                        )
                    )
        for check in result.get("suite", []) + result.get("checks", []):
            lines.append(
                ("Passed " if check["passed"] else "Failed ")
                + (
                    "checks"
                    if check["tests"] is None
                    else str(check["tests"]) + " tests"
                )
                + " · "
                + " ".join(check["command"])
            )
        if "findings" in result:
            lines.append("Quotes checked against Git. Interpretations require review.")
            for f in result["findings"]:
                lines.extend(
                    [
                        f["severity"]
                        + " · "
                        + f["interpretation"]
                        + " · "
                        + f["claim"],
                        f["path"] + ":" + str(f["line"]) + "  " + f["quote"],
                    ]
                )
        for text in result.get("unresolved", []):
            lines.append("Unresolved · " + str(text))
        if result.get("reason"):
            lines.append(result["reason"])
    return "\n".join(lines)


def describe_build(row, v, lines):
    if v.get("qualification") == "scripted":
        lines.append("Scripted qualification · local replies · no inference")
    lines.append(
        "Build " + v["build_name"] + " · local branches only · no merge or push"
    )
    if row["state"] == "preview":
        lines.extend(
            [
                "One approval · at most two attempts per assignment",
                f"Limit {v['per_request']:,} CC per call · maximum {row['scope']['costs']['upper_cc']:,} CC",
                "Rates per 1,000 tokens " + canonical(row["scope"]["costs"]["rates"]),
            ]
        )
    if v.get("auto"):
        lines += [
            "Automatic planning · " + v["strategy"] + " · up to 16 files",
            "Up to two planners with two read batches each. Planning and writing share this budget.",
        ]
        for k, g in v["grants"].items():
            lines.append(k + " · writable " + ", ".join(g["write"]))
            if g.get("create"):
                lines.append("New files directly inside " + ", ".join(g["create"]))
        for o in v["outcomes"]:
            lines.append(o["id"] + " · " + o["description"])
            if row["state"] == "preview":
                lines.append("  Checks " + canonical(o["checks"]))
                if o.get("target"):
                    lines.append(
                        "  "
                        + o["target"]
                        + " · "
                        + (
                            canonical(o["examples"])
                            if o.get("examples")
                            else "confirm examples before writing"
                        )
                    )
        lines.extend(v.get("explanations", []))
        if row.get("reason") == "signal:planChoice":
            for label, plan in zip(("A", "B"), v["options"], strict=True):
                lines.append("Plan " + label + " · " + plan["digest"][:12])
                for p in plan["parts"]:
                    lines.append(
                        "  "
                        + p["id"]
                        + " · "
                        + p["repo"]
                        + "/"
                        + p["path"]
                        + " · "
                        + p["goal"]
                        + " · after "
                        + canonical(p["needs"])
                    )
                    if p.get("rationale"):
                        lines.append("  Planner suggestion · " + p["rationale"])
                if plan["examples"]:
                    lines.append(canonical(plan["examples"]))
        if v.get("plan"):
            lines.append("Plan " + v["plan"])
        if v.get("examples"):
            lines.append("Proposed examples " + canonical(v["examples"]))
    for alias, m in v["members"].items():
        lines.append(alias + " · " + m["project"] + " · base " + m["base"])
        if row["state"] == "preview":
            lines.extend(
                [
                    "  Approved sources " + ", ".join(m["read"]),
                    "  Regression checks " + canonical(m["checks"]),
                ]
            )
            for path, sha in m["tests"].items():
                if v.get("auto") and any(
                    path == f"test_qtree_examples_{i}.py"
                    and o.get("target")
                    and not o.get("examples")
                    for i, o in enumerate(v["outcomes"])
                ):
                    lines.append("  Reserve " + path + " pending example confirmation")
                else:
                    lines.append("  Add registered test " + path + " · " + sha[:12])
    for p in v["requirements"]:
        label = p["id"] + " · " + p["repo"] + "/" + p["path"]
        if "citation" in p:
            c = p["citation"]
            lines.append(
                "Evidence · " + c["path"] + ":" + str(c["line"]) + " " + c["quote"]
            )
            lines.append("Covers " + ", ".join(p["covers"]) + " · " + p["goal"])
            if p.get("rationale"):
                lines.append("Planner suggestion · " + p["rationale"])
        if p.get("create"):
            label += " (new)"
        if p.get("needs"):
            label += " after " + ", ".join(p["needs"])
        result = v["assignments"].get(p["id"], {})
        lines.append(
            label
            + " · "
            + result.get(
                "status",
                "pending"
                if row["state"] not in ("failed", "cancelled")
                else "not completed",
            )
        )
        if row["state"] == "preview":
            lines.extend(["  " + p["goal"], "  Checks " + canonical(p["checks"])])
            if p.get("required"):
                lines.append("  Required " + canonical(p["required"]))
    if row["state"] == "preview":
        lines.append("Combined checks " + canonical(v["checks"]))
        if v["fixtures"]:
            lines.append("Registered fixtures " + canonical(v["fixtures"]))
    for reason in v.get("rejections", []):
        lines.append("Rejected attempt · " + reason)
    result = v["result"] or {}
    if result.get("reason"):
        lines.append(result["reason"])
    if row["state"] == "completed" and result.get("status") == "verified":
        lines.append("Decision · verified together")
        for alias, repo in result["repositories"].items():
            lines.extend(
                [
                    alias + " · " + repo["branch"],
                    repo["commit"],
                    "Changed " + ", ".join(repo["files"]),
                ]
            )
            for ident, reports in repo["parts"].items():
                count = sum(r["tests"] or 0 for r in reports)
                lines.append(
                    "  "
                    + ident
                    + " · "
                    + (str(count) + " tests passed" if count else "checks passed")
                )
            for check in repo["suite"]:
                lines.append(
                    "Passed "
                    + (str(check["tests"]) + " tests" if check["tests"] else "check")
                    + " · "
                    + " ".join(check["command"])
                )
        lines.append("Evidence " + result["evidence"])
    for check in result.get("suite", []):
        lines.append(
            ("Passed " if check["passed"] else "Failed ")
            + str(check["tests"] or "registered")
            + " checks · "
            + " ".join(check["command"])
        )
    return "\n".join(lines)


async def menu_for(a, project):
    from team import menu, option
    from team_workflows import ui_text

    from .run_card import card

    if a["op"] == "team-code-latest":
        if not project:
            return {"latest": None}
        rows = await service.request(project, "list")
        for row in rows:
            if "code" in row and row["state"] != "preview":
                return {"latest": card(row)}
        return {"latest": None}

    if not project:
        raise ValueError("Select a project with /project NAME first")
    op = a["op"]
    arg = a.get("args", "").strip()
    rid = a.get("run")
    selector = {"member": a["member"]} if "member" in a else {}
    if op == "team-code-starter":
        from team_workflows import ui

        if not isinstance(a.get("key"), str):
            raise ValueError("Open /team and select the change again")
        rid = await service.request(project, "code-starter", key=a["key"])
        return await ui(dict(op="result", args=rid), project)
    if op == "team-code-install":
        row = await service.request(
            project, "preview", code=dict(kind="install", source_run=rid)
        )
        return approval(row)
    if op == "team-code-inbox":
        rows = await service.request(project, "list")
        items = [
            option(r["code"]["brief"][:100], r["rid"], op="result", args=r["rid"])
            for r in rows
            if r.get("code", {}).get("supervised") and r["state"] == "preview"
        ]
        return menu(
            "Review proposals",
            project,
            items,
            body="A lead supplies exact edits in qtree desk or with qtree code --project "
            + project
            + " submit FILE.json. Review the preview before approving. No model can write in supervised mode.",
        )
    if op == "fanout":
        fields = arg.split(maxsplit=1)
        job = fields[0][2:]
        if not a.get("lab") and job in ("build", "fix"):
            if len(fields) > 1 and fields[1].startswith("--auto"):
                raise ValueError(
                    "Automatic planning requires /fanout --lab --build --auto DESCRIPTION"
                )
            if job == "fix" and (guided_menu := await guided(project)):
                return guided_menu
            return await menu_for(dict(op="team-code-inbox"), project)
        if len(fields) < 2:
            raise ValueError("Add a description after --" + job)
        text = fields[1]
        params = {}
        if job == "build" and text.startswith("--auto "):
            params["auto"] = True
            text = text[7:]
        if text.startswith("--from "):
            fields = text.split(maxsplit=2)
            if len(fields) != 3:
                raise ValueError("Use --from WORKFLOW_ID and a description")
            params["base_run"] = fields[1]
            text = fields[2]
        if text.startswith("--serial "):
            params["serial"] = True
            text = text[9:]
        if text.startswith("--external "):
            params["external"] = True
            text = text[11:]
        if a.get("lab"):
            params["mode"] = "lab"
        row = await service.preview(project, job, text, **params)
        return menu(
            "Review " + JOBS[job].lower(),
            row["rid"],
            [
                option(
                    "Approve workflow",
                    "Run the displayed plan",
                    op="team-flow-approve",
                    run=row["rid"],
                    proof=row["proof"],
                )
            ],
            body=ui_text(row),
        )
    if op == "team-code-history":
        rows = await service.request(project, "list")
        items = [
            option(
                (
                    "Scripted · "
                    if r.get("code", {}).get("qualification") == "scripted"
                    else ""
                )
                + r["name"]
                + " · "
                + r["state"],
                r["rid"],
                op="result",
                args=r["rid"],
            )
            for r in rows
            if "code" in r
        ]
        return (
            menu("Workflow history", project, items)
            if items
            else {"body": "No project workflows yet."}
        )
    if op == "team-code-view":
        from .viewer import start

        return {
            "body": "Private viewer on this machine. Link expires in 15 minutes.\n"
            + start(project, rid)
        }
    if op == "team-code-map":
        data = await service.query(project, "summary", rid=rid, **selector)
        items = [
            option(
                "Open interactive viewer",
                "Private local window",
                op="team-code-view",
                run=rid,
            )
        ]
        if selector:
            items = []
        for k, label in VIEWS.items():
            items.append(
                option(
                    label,
                    "Inspect " + k,
                    op="team-code-query",
                    run=rid,
                    kind=k,
                    **selector,
                )
            )
        return menu(
            "Explore code",
            project + " · " + data["revision"][:12],
            items,
            body=canonical(data["counts"]) + "\n" + "\n".join(data["issues"]),
        )
    if op == "team-code-query":
        kind = a["kind"]
        params = {k: a[k] for k in ("path", "line", "term", "offset") if k in a}
        data = await service.query(
            project, kind, rid=rid, limit=20, **params, **selector
        )
        items = []
        body = []
        for x in data["items"]:
            if kind == "source":
                body.append(str(x["line"]) + "  " + x["text"])
            elif isinstance(x, dict) and x.get("path") and x.get("status") != "deleted":
                items.append(
                    option(
                        x.get("name", x["path"]),
                        x["path"]
                        + " · "
                        + str(x.get("line", 1))
                        + " "
                        + x.get("proof", ""),
                        op="team-code-query",
                        kind="source",
                        **selector,
                        path=x["path"],
                        line=x.get("line", 1),
                        run=rid,
                    )
                )
                if kind == "changes":
                    body.append(x["diff"][:1300])
            else:
                body.append(canonical(x)[:1300])
        if len(data["items"]) == 20:
            items.append(
                option(
                    "More", "Next page", **{**a, "offset": params.get("offset", 0) + 20}
                )
            )
        items.append(
            option("Back to map", project, op="team-code-map", run=rid, **selector)
        )
        return menu(
            "Code · " + kind,
            data["revision"][:12],
            items,
            body="\n".join(body)
            or ("No entries" if not data["items"] else "Select an entry."),
        )
    raise ValueError("Unknown code action")


def approval(row):
    from team import menu, option
    from team_workflows import ui_text

    install = row["code"]["kind"] == "install"
    if row["code"].get("starter"):
        return menu(
            "Review change · " + row["project"],
            row["code"]["brief"] + " · 0 CC",
            [
                option(
                    "Approve and run",
                    "Test on a separate branch",
                    op="team-flow-approve",
                    run=row["rid"],
                    proof=row["proof"],
                ),
                option(
                    "Discard preview",
                    "Leave the project unchanged",
                    op="cancel",
                    args=row["rid"],
                ),
            ],
            body=ui_text(row),
        )
    return menu(
        "Review installation" if install else "Review supervised job",
        row["rid"],
        [
            option(
                "Approve installation" if install else "Approve workflow",
                "Execute exactly this preview",
                op="team-flow-approve",
                run=row["rid"],
                proof=row["proof"],
            ),
            option("Cancel", "Discard preview", op="cancel", args=row["rid"]),
        ],
        body=ui_text(row),
    )


def completed(row):
    from team import menu, option
    from team_workflows import ui_text

    rid = row["rid"]
    if (
        row["code"].get("starter")
        and (row["code"].get("result") or {}).get("status") == "verified"
    ):
        path = row["code"]["edits"][0]["path"]
        return menu(
            "Tested change · " + row["project"],
            path,
            [
                option(
                    "View tested file",
                    path,
                    op="team-code-query",
                    kind="source",
                    path=path,
                    line=1,
                    run=rid,
                ),
                option(
                    "View original",
                    path,
                    op="team-code-query",
                    kind="source",
                    path=path,
                    line=1,
                ),
                option("Job history", "Check your results", op="team-code-history"),
            ],
            body=ui_text(row),
        )
    items = [
        option("Explore this revision", "Map and evidence", op="team-code-map", run=rid)
    ]
    if row["code"].get("members"):
        items = [
            option(
                "Explore " + alias,
                m["project"],
                op="team-code-map",
                run=rid,
                member=alias,
            )
            for alias, m in row["code"]["members"].items()
        ]
    result = row["code"]["result"] or {}
    if (
        result.get("artifact")
        and result.get("status") == "verified"
        and row["code"].get("supervised")
    ):
        items.append(
            option(
                "Review installation",
                "Requires separate approval",
                op="team-code-install",
                run=rid,
            )
        )
    if isinstance(result, dict) and result.get("branch"):
        items.append(
            option(
                "Build feature from branch (lab)",
                result["branch"],
                draft=f"/fanout --lab --build --from {rid} ",
            )
        )
        for job in ("review", "research"):
            items.append(
                option(
                    JOBS[job] + " from branch",
                    result["branch"],
                    draft=f"/fanout --{job} --from {rid} ",
                )
            )
    items.append(option("Workflow history", "All project jobs", op="team-code-history"))
    from .run_card import card

    return menu("Project result", rid, items, body=ui_text(row), evidence=card(row))
