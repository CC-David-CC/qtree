"""App and operator interfaces over the private project-home connection."""

from qtree_flow import Journal
from qtree_flow.policies import digest
from team_git import git

from . import flow, index, work


def map_query(directory, project, rid, request):
    repo, conf = work.policy(project)
    request = dict(request)
    alias = request.pop("member", None)
    if alias is not None and not rid:
        raise ValueError("Choose a build before a repository")
    if rid:
        with Journal(directory) as j:
            row = j.run(rid)
        ctx = row["scope"].get("context") or {}
        if (
            row["project"] != project
            or ctx.get("code") != flow.VERSION
            or digest(conf) != ctx["profile"]
        ):
            raise ValueError("Wrong map scope")
        result = (row["result"] or {}).get("value") or {}
        if ctx.get("assembly"):
            alias = ctx["owner"] if alias is None else alias
            if alias not in ctx["members"]:
                raise ValueError("Unknown member")
            member = ctx["members"][alias]
            project = member["project"]
            repo, conf = work.policy(project)
            if digest(conf) != member["profile"]:
                raise ValueError("Member profile changed")
            paths = set(conf["read"])
            rev = member["base"]
            compare = None
            if row["state"] == "completed" and result.get("status") == "verified":
                compare = rev
                rev = result["repositories"][alias]["commit"]
                paths.update(result["repositories"][alias]["files"])
            m = index.build(
                project,
                repo,
                rev,
                sorted(paths),
                compare=compare,
                history=False,
                semantic=False,
            )
        elif alias is not None:
            raise ValueError("Member selection requires a coordinated build")
        elif (
            row["state"] == "completed"
            and isinstance(result, dict)
            and result.get("commit")
        ):
            m = index.build(
                project,
                repo,
                result["commit"],
                sorted(set(conf["read"] + work.test_paths(result))),
                compare=ctx["base"],
                coverage=result["coverage"],
                history=conf.get("history", True),
                semantic=conf.get("semantic", True),
            )
        else:
            m = flow.pinned_map(ctx, repo, conf)
    else:
        base = git(repo, "rev-parse", "HEAD")
        m = index.build(
            project,
            repo,
            base,
            conf["read"],
            compare=conf.get("review"),
            history=conf.get("history", True),
            semantic=conf.get("semantic", True),
        )
    if request == {"kind": "summary"}:
        return dict(
            revision=m["revision"],
            compare=m["compare"],
            id=m["id"],
            issues=m["issues"],
            counts={
                k: len(m[k])
                for k in ("files", "symbols", "edges", "changes", "history", "coverage")
            },
        )
    if request == {"kind": "viewer"}:
        return {
            k: m[k]
            for k in (
                "id",
                "revision",
                "compare",
                "files",
                "symbols",
                "edges",
                "changes",
                "history",
                "coverage",
                "issues",
            )
        }
    return index.query(project, m, request)


def review_key(row, summary):
    if row["reason"] == "signal:planChoice" and summary.get("auto"):
        data = summary["options"]
    elif row["reason"] == "signal:examplesApproval" and summary.get("auto"):
        data = [summary["plan"], summary["examples"]]
    elif row["reason"] == "signal:examplesApproval":
        data = summary["requirements"]
    elif row["reason"] == "signal:openaiApproval":
        data = summary["sharing"]
    else:
        return None
    return digest([row["proof"], row["reason"], data])


def check_control(j, row, action, key, value, proof):
    if action == "signal":
        expected = review_key(row, flow.summary(j, row))
        if (
            row["state"] != "paused"
            or not expected
            or key != row["reason"][7:]
            or type(value) is not bool
            or expected != proof
        ):
            raise ValueError(
                "Review the current request and provide its confirmation digest"
            )
    if action == "approve" and row["state"] == "preview":
        ctx = row["scope"]["context"]
        if ctx.get("supervised"):
            from . import supervised

            supervised.current(ctx)
        else:
            flow.context_files(ctx)


async def request(project, action, **options):
    from team_workflows import call

    return await call(project=project, action=action, **options)


async def preview(project, kind, brief, **options):
    return await request(
        project, "preview", code=dict(kind=kind, brief=brief, **options)
    )


async def query(project, kind, *, rid=None, **params):
    return await request(project, "code-map", rid=rid, params=dict(kind=kind, **params))


async def approve(row):
    return await request(row["project"], "approve", rid=row["rid"], proof=row["proof"])


async def confirm(row, value):
    return await request(
        row["project"],
        "signal",
        rid=row["rid"],
        key=row["waiting"]["key"],
        proof=row["confirmation"],
        value=value,
    )
