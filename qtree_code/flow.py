"""Explicit v1 application. No approval, tool selection or scheduling in prompts."""

from __future__ import annotations

import copy
import json

import team_engine
from qtree_flow import Action, Engine, Journal, Output, Worker, webos
from qtree_flow.audit import audit
from qtree_flow.policies import digest
from qtree_harness.core import match, ref
from qtree_harness.registry import keys
from team_git import git

from . import assembly, diagnose, index, packets, sandbox, work

VERSION = "code-1"
KINDS = ("fix", "build", "research", "review")
CONTROL = Worker("code-home", 4, capabilities=("code",))
OPENAI = ("gpt-6.3-astra", "max", "default")


def task(use, **inputs):
    return dict(op="task", use=use, max_cc=0, input=inputs)


def branch(test, yes, no):
    return {"op": "branch", "if": test, "then": yes, "else": no}


def sequence(*steps):
    return dict(op="sequence", steps=list(steps))


def generation(ctx, i, round_id, prompt):
    worker = ctx["workers"][(i + round_id) % len(ctx["workers"])]
    return dict(
        op="task",
        use="generate",
        input={"prompt": prompt, "max_tokens": 128 if worker.endswith("-cpu") else 512},
        resources=dict(workers=[worker]),
        max_cc=ctx["per_request"],
        wait_for_slot=900,
    )


def writer(ctx, i):
    states = {}
    for r in range(2):
        for b in range(3):
            key = f"try{r}read{b}"
            prep = dict(
                task(
                    "packet",
                    part=i,
                    parts=ref("steps.requirements.value"),
                    prior=ref("prev"),
                    batch=b,
                    round=r,
                ),
                id="packet",
            )
            generate = generation(ctx, i, r, ref("prev.prompt"))
            reply = dict(
                op="fallback",
                body=generate,
                otherwise=dict(op="value", value=None),
                on=["failed", "unavailable", "invalid"],
            )
            judge = task(
                "evaluate",
                packet=ref("steps.packet.value"),
                reply=ref("prev"),
                part=i,
                parts=ref("steps.requirements.value"),
                batch=b,
            )
            rules = [
                {"if": match("prev.status", "accepted"), "goto": "$done"},
                {"if": match("prev.status", "unresolved"), "goto": "$done"},
            ]
            if b < 2:
                rules.append(
                    {"if": match("prev.status", "query"), "goto": f"try{r}read{b + 1}"}
                )
            states[key] = dict(
                do=sequence(prep, reply, judge),
                rules=[
                    dict(
                        rule,
                        **{
                            "if": {"and": [{"truth": ref("last.accepted")}, rule["if"]]}
                        },
                    )
                    for rule in rules
                ],
                on=dict(success="try1read0" if r == 0 else "$done", default="$failed"),
            )
    selected = {"in": [i, ref("steps.probe.value.selected")]}
    return dict(
        branch(
            selected,
            dict(op="machine", start="try0read0", states=states, max=6),
            dict(op="value", value=dict(status="unchanged", part=i)),
        ),
        id=f"part{i}",
    )


def compile_flow(ctx):
    if ctx.get("supervised"):
        from . import supervised

        return supervised.compile_flow(ctx)
    if ctx.get("auto"):
        from .automatic import compile_flow as compile_auto

        return compile_auto(ctx)
    if ctx.get("assembly"):
        return assembly.compile_flow(ctx)
    count = ctx["count"]
    steps = []
    drafts = {}
    for i in ctx["drafts"]:
        steps.extend(
            [
                dict(task("draft", part=i), id=f"ask{i}"),
                dict(generation(ctx, i, 0, ref("prev.prompt")), id=f"draft{i}"),
            ]
        )
        drafts[str(i)] = ref(f"steps.draft{i}.value")
    locate = ctx.get("investigate")
    source = "registered" if locate else "requirements"
    steps.append(dict(task("requirements", drafts=drafts), id=source))
    if ctx["kind"] == "build":
        steps.append(
            dict(
                op="approve",
                name="examplesApproval",
                message="Confirm the displayed examples and requirements before implementation.",
            )
        )
    parts = ref("steps.requirements.value")
    steps.append(
        dict(task("probe", parts=ref("steps." + source + ".value")), id="probe")
    )
    discovery = []
    if locate:
        search = ref("steps.search.value")

        def attempt(i):
            return sequence(
                generation(ctx, 0, i, ref("steps.search.value.prompt")),
                task("diagnose", search=search, reply=ref("prev")),
            )

        discovery = [
            dict(task("search"), id="search"),
            dict(
                op="fallback",
                id="requirements",
                body=attempt(0),
                otherwise=attempt(1),
                on=["failed", "invalid", "unavailable"],
            ),
        ]
    fan = dict(
        op="parallel",
        id="writers",
        steps=[writer(ctx, i) for i in range(count)],
        accept="all",
        collect="values",
    )
    if ctx["kind"] in packets.READ_ROLES:
        finish = task("report", results=ref("prev"), parts=parts)
    else:
        offer = dict(task("offer", results=ref("prev"), parts=parts), id="sharing")
        decide = branch(
            match("prev.offer", True),
            sequence(
                dict(
                    op="approve",
                    name="openaiApproval",
                    message="Share exactly the displayed project request with OpenAI once? Separate account usage applies.",
                ),
                task("codex", prompt=ref("prev.prompt")),
                task(
                    "recheck",
                    parts=parts,
                    offer=ref("steps.sharing.value"),
                    reply=ref("prev"),
                ),
            ),
            dict(op="value", value=ref("prev.results")),
        )
        finish = sequence(
            offer,
            decide,
            task(
                "integrate",
                parts=parts,
                results=ref("prev"),
                probe=ref("steps.probe.value"),
            ),
        )
    steps.append(
        branch(
            match("prev.ready", True),
            sequence(*discovery, fan, finish),
            dict(op="terminate", state="failed", value=ref("prev")),
        )
    )
    return dict(
        schema=1,
        name="project-" + ctx["kind"],
        version=1,
        limit=ctx["limit"],
        budget_cc=ctx["max_cc"],
        root=sequence(*steps),
    )


def scope(project, request, directory):
    keys(
        request,
        ["kind", "brief"],
        [
            "base_run",
            "compare_run",
            "part",
            "workers",
            "serial",
            "max_cc",
            "external",
            "auto",
        ],
    )
    kind = request["kind"]
    if kind not in KINDS or not project:
        raise ValueError("Choose project and workflow")
    for key in ("serial", "external", "auto"):
        if key in request and type(request[key]) != bool:
            raise ValueError("Use Boolean workflow options")
    if request.get("part") and kind in packets.READ_ROLES:
        raise ValueError("Parts are edit targets")
    if request.get("compare_run") and kind != "review":
        raise ValueError("Comparison requires a review")
    brief = team_engine.safe_text(request["brief"])
    if len(brief) > 1800:
        raise ValueError("Narrow the request to 1,800 characters")
    repo, conf = work.policy(project)
    if request.get("auto"):
        if kind != "build" or "automatic" not in conf:
            raise ValueError("Choose a project with an automatic build profile")
        return assembly.scope(project, conf, brief, request, VERSION, OPENAI)
    if kind == "build" and "assembly" in conf:
        return assembly.scope(project, conf, brief, request, VERSION, OPENAI)
    head = git(repo, "rev-parse", "HEAD")

    def pinned(key, default):
        rid = request.get(key)
        if not rid:
            return default, None
        with Journal(directory) as j:
            r = j.run(rid)
        c = r["scope"].get("context") or {}
        result = (r.get("result") or {}).get("value") or {}
        if (
            r["state"] != "completed"
            or r["project"] != project
            or c.get("code") != VERSION
            or c["profile"] != digest(conf)
            or c["kind"] not in ("fix", "build")
            or result.get("status") != "verified"
            or c.get("assembly")
            or git(repo, "rev-parse", "refs/heads/" + result["branch"])
            != result["commit"]
        ):
            raise ValueError("Select a tested, unchanged branch of this project")
        return result["commit"], result

    base, previous = pinned("base_run", head)
    compare = None
    if kind == "review":
        compare, _ = pinned(
            "compare_run", previous["base"] if previous else conf.get("review")
        )
        if not compare:
            try:
                compare = git(repo, "rev-parse", head + "^")
            except ValueError:
                raise ValueError(
                    "Select a tested branch or register a comparison commit"
                ) from None
        if compare == base:
            raise ValueError("Choose different revisions")
    if request.get("external") and (kind != "research" or not conf.get("external")):
        raise ValueError("Register external source snapshots separately for research")
    coverage = previous["coverage"] if previous else []
    m = index.build(
        project,
        repo,
        base,
        sorted(set(conf["read"] + work.test_paths(previous))),
        compare=compare,
        history=conf.get("history", True),
        external=conf.get("external") if request.get("external") else None,
        coverage=coverage,
        semantic=conf.get("semantic", True),
    )
    if kind == "review" and not m["changes"]:
        raise ValueError("No changes in approved files")
    locate = kind == "fix" and "diagnose" in conf
    if locate:
        if request.get("part") or git(repo, "status", "--porcelain"):
            raise ValueError("Use a clean checkout and let the home find the target")
        rule = conf["diagnose"]
        if not set(rule["paths"]) <= {f["path"] for f in m["files"]}:
            raise ValueError("Missing investigation source")
        parts = [
            dict(
                goal="Reproduce the failure, locate one function and test a repair.",
                **{k: v for k, v in rule.items() if k != "paths"},
            )
        ]
    elif kind in packets.READ_ROLES:
        parts = [dict(goal=g) for g in packets.READ_ROLES[kind]]
    else:
        parts = conf.get(kind, [])
        if request.get("part"):
            parts = [p for p in parts if p["path"] == request["part"]]
        if not parts:
            raise ValueError(
                "Register an independent test or feature target on the home first"
            )
        if any(
            p["path"] not in {f["path"] for f in m["files"]} and not p.get("create")
            for p in parts
        ):
            raise ValueError("Missing target")
        if git(repo, "status", "--porcelain"):
            raise ValueError("Clean the home checkout before editing")
    cap = conf.get("max_cc", 100000)
    budget = request.get("max_cc", cap)
    if type(budget) != int or not 0 < budget <= cap:
        raise ValueError("Choose an approved CC budget")
    return dict(
        code=VERSION,
        application_revision=2,
        project=project,
        kind=kind,
        brief=brief,
        base=base,
        head=head,
        compare=compare,
        profile=digest(conf),
        map=m["id"],
        checks=conf["checks"],
        count=len(parts),
        **({"investigate": True, "independent_retry": True} if locate else {}),
        paths=rule["paths"] if locate else [p["path"] for p in parts if "path" in p],
        read=[x["path"] for x in m["files"]],
        inherited=work.test_paths(previous),
        measured=coverage,
        external=bool(request.get("external")),
        openai=bool(conf.get("openai") and kind in ("fix", "build")),
        codex=list(OPENAI),
        max_cc=budget,
        per_request=min(budget, conf.get("per_request", 18000)),
        drafts=[
            i
            for i, p in enumerate(parts)
            if kind == "build" and p.get("target") and not p.get("examples")
        ],
        requirements=[{k: v for k, v in p.items() if k != "fixture"} for p in parts],
        limit=1 if request.get("serial") else 4,
        service=1,
    )


def live(ctx, ids=None):
    from .parent import find

    project = ctx["project"]
    _, conf = work.policy(project)
    q = webos.launcher()
    pool = {w.id: w for w in webos.discover(q, include_readers=True)}
    allowed = ctx.get("allowed") or conf.get("workers") or list(pool)
    if ids is None:
        ids = [k for k in allowed if k in pool and pool[k].processor == "gpu"]
    if (
        not isinstance(ids, list)
        or not ids
        or len(ids) != len(set(ids))
        or not all(isinstance(k, str) and k in pool and k in allowed for k in ids)
    ):
        raise ValueError("Choose currently eligible WebOS groups")
    if ctx.get("assembly") and any(pool[i].processor != "gpu" for i in ids):
        raise ValueError("Coordinated builds use independent GPU writers")
    parents = {}
    for w in ids:
        if pool[w].processor != "cpu":
            continue
        parent = find(ctx, w)
        if not parent:
            raise ValueError(
                "CPU requires an operator-prepared PCC parent for this project"
            )
        offer = q.chat_cache(parent["thread"], "quote-cpu", target=w)
        if any(offer[k] != parent[k] for k in ("turn", "thread", "quote")):
            raise ValueError("CPU parent changed")
        parents[w] = parent
    bindings = {k: v.get("binding") for k, v in parents.items()}
    if ctx.setdefault("parents", bindings) != bindings:
        raise ValueError("Approved checkpoint scope changed")
    action = webos.action(q, parents=parents)
    action.version = digest([VERSION, parents])
    return [pool[w] for w in ids], action


def pinned_map(ctx, repo, conf):
    try:
        return index.read(ctx["project"], ctx["map"])
    except ValueError:
        m = index.build(
            ctx["project"],
            repo,
            ctx["base"],
            sorted(set(conf["read"] + ctx.get("inherited", []))),
            compare=ctx["compare"],
            history=False if ctx.get("assembly") else conf.get("history", True),
            semantic=False if ctx.get("assembly") else conf.get("semantic", True),
            coverage=ctx.get("measured", []),
            external=conf.get("external") if ctx["external"] else None,
            refresh=True,
        )
        if m["id"] != ctx["map"]:
            raise ValueError("Pinned map could not be reproduced")
        return m


def context_files(ctx):
    if ctx.get("assembly"):
        assembly.current(ctx)
    repo, conf = work.policy(ctx["project"])
    if digest(conf) != ctx["profile"] or git(repo, "rev-parse", "HEAD") != ctx["head"]:
        raise ValueError("Project or profile changed")
    m = pinned_map(ctx, repo, conf)
    files = index.sources(
        repo, ctx["base"], sorted(set(conf["read"] + ctx.get("inherited", [])))
    )
    if ctx["external"]:
        files.update(conf["external"])
    return m, files, conf


def config(ctx, backend=None, codex=None):
    if ctx.get("supervised"):
        from . import supervised

        return supervised.config(ctx, backend)
    if ctx.get("assembly"):
        if (
            ctx.get("code") != VERSION
            or ctx["assembly"] not in assembly.SUPPORTED
            or ctx["application_revision"] != 3
        ):
            raise ValueError("Unsupported build revision")
        if ctx.get("auto"):
            from . import planning
            from .automatic import Automatic

            if ctx["auto"] != planning.VERSION:
                raise ValueError("Unsupported planning revision")
            build = Automatic(ctx)
        else:
            build = assembly.Build(ctx)
        workers, generate = backend or live(ctx, ctx["workers"])
        if [w.id for w in workers] != ctx["workers"]:
            raise ValueError("Worker scope changed")
        return dict(
            workers=[CONTROL, *workers],
            actions=dict(build.actions(), generate=generate),
        )
    if (
        ctx.get("code") != VERSION
        or ctx.get("application_revision") != 2
        or ctx["codex"] != list(OPENAI)
    ):
        raise ValueError("Unsupported code ABI")
    m, files, conf = context_files(ctx)
    workers, generate = backend or live(ctx, ctx["workers"])
    if [w.id for w in workers] != ctx["workers"]:
        raise ValueError("Worker scope changed")
    parts = copy.deepcopy(ctx["requirements"])
    for p in parts:
        if ctx.get("investigate"):
            if "fixture" in conf["diagnose"]:
                p["fixture"] = conf["diagnose"]["fixture"]
        elif "path" in p:
            original = next(x for x in conf[ctx["kind"]] if x["path"] == p["path"])
            if "fixture" in original:
                p["fixture"] = original["fixture"]

    def requirements(call, d):
        items = copy.deepcopy(parts)
        for key, reply in d["drafts"].items():
            obj = packets.parse(reply)
            keys(obj, ["examples"])
            part = items[int(key)]
            part["examples"] = work.examples(part, obj["examples"])
        return items

    def probe(call, d):
        if ctx["kind"] in packets.READ_ROLES:
            return dict(ready=True, selected=list(range(ctx["count"])))
        evidence = work.probe(ctx, d["parts"])
        if ctx.get("investigate") and not evidence["ready"]:
            evidence.update(
                status="unresolved",
                reason="Registered check failed to run."
                if evidence["unresolved"]
                else "No registered failure reproduced.",
            )
        return evidence

    def packet(call, d):
        worker = ctx["workers"][(d["part"] + d["round"]) % len(ctx["workers"])]
        if worker.endswith("-cpu"):
            return dict(
                prompt=packets.reader_packet(
                    ctx,
                    m,
                    files,
                    d["parts"][d["part"]],
                    d["prior"]["evidence"] if d["batch"] else None,
                    shared=ctx.get("parents", {}).get(worker),
                )
            )
        if d["batch"]:
            return dict(prompt=d["prior"]["prompt"])
        part = d["parts"][d["part"]]
        if ctx.get("independent_retry") and d["round"] and d["prior"].get("reports"):
            part = diagnose.retry(part, d["prior"]["reports"])
        text = packets.initial(ctx, m, files, part)
        if d["round"]:
            text += (
                "\nPrevious attempt rejected. "
                + d["prior"].get("reason", "")
                + ". Try a corrected JSON answer."
            )
        return dict(prompt=team_engine.safe_text(text))

    async def ask(call, d):
        if not ctx["openai"]:
            raise ValueError("Codex unavailable")
        if codex:
            return await codex(d["prompt"])
        text = await team_engine.openai(
            d["prompt"],
            settings=(
                "--model",
                OPENAI[0],
                "-c",
                'model_reasoning_effort="max"',
                "-c",
                'service_tier="default"',
            ),
        )
        call.mark(answer=text, request=digest(d["prompt"]))
        return text

    def recover(call, d):
        from qtree_flow import Unconfirmed

        if (call.checkpoint or {}).get("request") != digest(d["prompt"]):
            raise Unconfirmed()
        return call.checkpoint["answer"]

    def recheck(call, d):
        offer = d["offer"]
        result = offer["results"]
        try:
            obj = packets.parse(d["reply"])
            keys(obj, [str(i) for i in offer["failed"]])
            for i in offer["failed"]:
                result[i] = work.candidate(ctx, d["parts"], i, obj[str(i)])
        except (ValueError, TypeError, KeyError, RecursionError):
            pass
        return result

    def integrate(call, d):
        results = d["results"]
        probe = d["probe"]
        if not all(
            results[i].get("status") == "accepted" and results[i]["part"] == i
            for i in probe["selected"]
        ):
            return Output(
                dict(
                    status="unresolved",
                    parts=results,
                    baseline=probe["baseline"],
                    **(
                        {
                            "reason": "No proposed edit passed the registered checks. No branch was created."
                        }
                        if ctx.get("investigate")
                        else {}
                    ),
                ),
                success=False,
            )
        checked = [results[i] for i in probe["selected"]]
        out = work.deliver(ctx, call.run, d["parts"], checked)
        if ctx.get("investigate"):
            out["diagnosis"] = d["parts"][0]["diagnosis"]
        return Output(
            dict(out, baseline=probe["baseline"]), success=out["status"] == "verified"
        )

    fns = dict(
        requirements=requirements,
        probe=probe,
        packet=packet,
        draft=lambda c, d: dict(
            prompt=packets.short(
                packets.initial(ctx, m, files, parts[d["part"]], "draft"),
                780
                if ctx["workers"][d["part"] % len(ctx["workers"])].endswith("-cpu")
                else 16000,
            )
        ),
        evaluate=lambda c, d: packets.check(ctx, m, files, d["parts"], d),
        report=lambda c, d: packets.report(
            ctx,
            m,
            d["parts"],
            d["results"],
            [sandbox.check(work.material(ctx, []), a) for a in ctx["checks"]]
            if ctx["kind"] == "review"
            else [],
        ),
        offer=lambda c, d: packets.offer(ctx, d["results"], d["parts"], m, files),
        recheck=recheck,
        integrate=integrate,
    )
    if ctx.get("investigate"):
        fns.update(
            search=lambda c, d: diagnose.shortlist(ctx, m, files),
            diagnose=lambda c, d: diagnose.resolve(d["search"], d["reply"], parts[0]),
        )
    actions = {
        k: Action(v, "code", version=VERSION, repeatable=True) for k, v in fns.items()
    }
    actions.update(
        generate=generate,
        codex=Action(
            ask,
            "code",
            recover=recover,
            version=VERSION,
            description="Optional single separate OpenAI account request after human review",
        ),
    )
    return dict(workers=[CONTROL, *workers], actions=actions)


def plan(directory, project, request, *, backend=None, rid=None, save=True, codex=None):
    request = dict(request)
    mode = request.pop("mode", "lab" if backend else "supervised")
    if mode == "supervised":
        from . import supervised

        return supervised.plan(directory, project, request, backend, rid, save)
    if mode != "lab":
        raise ValueError("Unknown project mode")
    ctx = scope(project, request, directory)
    backend = backend or live(ctx, request.get("workers"))
    ctx["workers"] = [w.id for w in backend[0]]
    if backend[1].capability != "webos" or any(
        w.handles("code", {}) for w in backend[0]
    ):
        raise ValueError("Invalid writer capability")
    spec = compile_flow(ctx)
    with Engine(directory, **config(ctx, backend, codex)) as e:
        data = e.plan(spec, context=ctx)
        return e.j.create(**data, project=project, rid=rid) if save else data


def summary(j, row):
    ctx = row["scope"]["context"]
    data = {
        k: ctx[k]
        for k in (
            "kind",
            "brief",
            "base",
            "compare",
            "map",
            "read",
            "paths",
            "workers",
            "external",
            "requirements",
            "checks",
            "openai",
            "codex",
            "per_request",
        )
    }
    if ctx.get("assembly"):
        data.update(
            members=ctx["members"],
            build_name=ctx["build_name"],
            qualification=ctx.get("qualification"),
            fixtures=ctx["fixtures"],
            assignments={},
        )
    if ctx.get("auto"):
        data.update(
            auto=ctx["auto"],
            outcomes=ctx["outcomes"],
            strategy=ctx["strategy"],
            grants=ctx["grants"],
        )
    if ctx.get("supervised"):
        for key in (
            "supervised",
            "catalog",
            "edits",
            "installation",
            "bundle",
            "starter",
        ):
            if key in ctx:
                data[key] = ctx[key]
    data["investigate"] = ctx.get("investigate", False)
    data["parents"] = ctx.get("parents", {})
    data["result"] = (row.get("result") or {}).get("value")
    if ctx.get("assembly") and not isinstance(data["result"], dict):
        data["result"] = None
    for a in j.db.execute(
        "SELECT action,path,result FROM attempts WHERE rid=? ORDER BY start",
        (row["rid"],),
    ):
        data["stage"] = a["action"]
        v = (json.loads(a["result"]) if a["result"] else {}).get("value")
        if ctx.get("auto") and isinstance(v, dict):
            if a["action"] == "decide" and v.get("options"):
                data["options"] = v["options"]
                data["explanations"] = v["explanations"]
            if a["action"] in ("select_plan", "seal") and v.get("parts"):
                data["requirements"] = v["parts"]
                data["plan"] = v["digest"]
                data["examples"] = v.get("examples", {})
        if a["action"] == "requirements" and v:
            data["requirements"] = [
                {k: z for k, z in p.items() if k != "fixture"} for p in v
            ]
        if a["action"] == "diagnose" and isinstance(v, list):
            data["diagnosis"] = v[0]["diagnosis"]
        if (
            (ctx.get("investigate") or ctx.get("assembly"))
            and a["action"] == "evaluate"
            and v
            and v.get("status") in ("rejected", "unresolved")
        ):
            data.setdefault("rejections", []).append(v.get("reason", "Edit rejected"))
        if ctx.get("assembly") and a["action"] == "evaluate" and v:
            data["assignments"][v["part"]] = dict(
                status=v["status"], reason=v.get("reason")
            )
        if a["action"] == "probe":
            data["probe"] = v
        if (
            a["action"] == "offer"
            and v
            and v.get("offer")
            and row["reason"] == "signal:openaiApproval"
        ):
            data["sharing"] = dict(prompt=v["prompt"], hash=v["hash"])
    return data


def replay(j, row):
    rid = row["rid"]
    result = audit(j, rid)
    ctx = row["scope"]["context"]
    if compile_flow(ctx) != row["spec"]:
        raise ValueError("Compiled graph changed")
    trace = j.inspect(rid)
    for item in trace["attempts"]:
        if item["action"] == "codex" and (
            not j.signal(rid, "openaiApproval")
            or j.signal(rid, "openaiApproval")[0] != "true"
        ):
            raise ValueError("Missing Codex decision")
    if ctx.get("supervised"):
        from . import supervised

        supervised.replay(ctx, trace)
        return dict(
            result, new_cc=0, workflow=ctx["kind"], result=summary(j, row)["result"]
        )
    shared = [x for x in trace["attempts"] if x["action"] == "codex"]
    if len(shared) > 1:
        raise ValueError("Unexpected duplicate Codex request")
    if ctx.get("assembly"):
        if ctx.get("auto"):
            from .automatic import replay as replay_auto

            replay_auto(ctx, trace, j)
        else:
            assembly.replay(ctx, trace)
        return dict(
            result, new_cc=0, workflow="build", result=summary(j, row)["result"]
        )
    if (
        ctx["kind"] == "build"
        and any(x["action"] == "probe" for x in trace["attempts"])
        and (
            not j.signal(rid, "examplesApproval")
            or j.signal(rid, "examplesApproval")[0] != "true"
        )
    ):
        raise ValueError("Examples not confirmed")
    final = (row.get("result") or {}).get("value")
    if row["state"] == "completed" and ctx["kind"] in ("fix", "build"):
        if (
            not isinstance(final, dict)
            or final.get("status") != "verified"
            or not final.get("suite")
            or not all(x["passed"] for x in final["suite"])
        ):
            raise ValueError("Missing accepted test evidence")
        if not set(final["files"]) <= set(ctx["paths"] + work.test_paths(final)):
            raise ValueError("Out-of-scope delivery")
        if ctx.get("investigate"):
            plans = [
                a["result"]["value"]
                for a in trace["attempts"]
                if a["action"] == "diagnose" and a["result"]["success"]
            ]
            if (
                len(plans) != 1
                or plans[0][0]["diagnosis"] != final.get("diagnosis")
                or set(final["files"]) - set(work.test_paths(final))
                != {plans[0][0]["path"]}
                or not any(
                    r["reproduced"] for b in final["baseline"] for r in b["results"]
                )
            ):
                raise ValueError("Missing repair evidence")
        integration = [a for a in trace["attempts"] if a["action"] == "integrate"]
        if len(integration) != 1 or integration[0]["result"]["value"] != final:
            raise ValueError("Integration receipt mismatch")
    return dict(
        result,
        new_cc=0,
        workflow=ctx["kind"],
        result=summary(j, row)["result"],
        transitions=[
            r["body"] for r in trace["decisions"] if r["kind"].startswith("transition-")
        ],
    )
