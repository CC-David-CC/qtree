"""Reopen an assigned build locally. Rerun frozen checks without any inference."""

import argparse
import json

import team_workflows as api
from qtree_code import assembly, work
from qtree_flow.policies import digest
from team_git import git


def rerun(files, records):
    reports = assembly.report(files, [r["command"] for r in records])
    if any(
        not new["passed"] or new["tests"] != old["tests"]
        for new, old in zip(reports, records, strict=True)
    ):
        raise ValueError("Check failed or test count changed")
    return sum(r["tests"] or 0 for r in reports)


def verify(rid):
    trace = api.dispatch("inspect", rid=rid)
    ctx = trace["scope"]["context"]
    if not ctx.get("assembly") or trace["state"] not in ("completed", "failed"):
        raise ValueError("Select a terminal coordinated build")
    replay = api.dispatch("replay", rid=rid)
    if replay["new_cc"] or not replay["settled"]:
        raise ValueError("Unsettled run")
    if ctx.get("auto") and trace["state"] == "completed":
        from qtree_code.planning import effective

        (sealed,) = [
            a["result"]["value"]
            for a in trace["attempts"]
            if a["action"] == "seal" and a["result"]["success"]
        ]
        ctx = effective(ctx, sealed)
    repos = assembly.current(ctx)
    calls = [a for a in trace["attempts"] if a["action"] == "generate"]
    started = next(e["at"] for e in trace["events"] if e["event"] == "approve")
    ended = next(e["at"] for e in trace["events"] if e["event"] == trace["state"])
    summary = dict(
        build=ctx["build_name"],
        version=ctx["assembly"],
        track=ctx.get("qualification", "live"),
        state=trace["state"],
        seconds=round(ended - started, 3),
        calls=len(calls),
        cc=trace["charged"],
        replay_cc=replay["new_cc"],
        workers=len({a["worker"] for a in calls}),
        concurrency=trace["concurrency"],
        rejections=sum(
            a["action"] == "evaluate" and not a["result"]["success"]
            for a in trace["attempts"]
        ),
    )
    ref = "refs/heads/task/" + rid + "/tested"
    if trace["state"] == "failed":
        if any(git(repo, "for-each-ref", ref) for repo in repos.values()):
            raise ValueError("Check incomplete or conflicting branch delivery")
        return dict(summary, branches=0)
    result = trace["result"]["value"]
    selected = {}
    regressions = 0
    assignments = 0
    fixtures = work.policy(ctx["project"])[1][
        "automatic" if ctx.get("auto") else "assembly"
    ].get("fixtures", {})
    if {k: digest(s) for k, s in fixtures.items()} != ctx["fixtures"]:
        raise ValueError("Integration fixture changed")
    for alias, repo in repos.items():
        row = result["repositories"][alias]
        commit = git(repo, "rev-parse", ref)
        if (
            commit != row["commit"]
            or git(repo, "rev-parse", commit + "^{tree}") != row["tree"]
            or git(repo, "show", "-s", "--format=%P", commit) != row["base"]
            or sorted(
                git(
                    repo, "diff", "--name-only", "--no-renames", row["base"], commit
                ).splitlines()
            )
            != row["files"]
        ):
            raise ValueError("Review branch moved or changed")
        policy = work.policy(row["project"])[1]
        files = assembly.snapshot(repo, commit, policy, row["files"])
        for path, sha in ctx["members"][alias]["tests"].items():
            if digest(files[path]) != sha:
                raise ValueError("Registered acceptance test changed")
        regressions += rerun(files, row["suite"])
        assignments += sum(rerun(files, reports) for reports in row["parts"].values())
        selected.update({alias + "/" + name: text for name, text in files.items()})
    selected.update({"acceptance/" + k: text for k, text in fixtures.items()})
    joined = rerun(selected, result["suite"])
    return dict(
        summary,
        branches=len(repos),
        regressions=regressions,
        assignments=assignments,
        joined=joined,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("runs", nargs="+")
    for run in parser.parse_args().runs:
        print(json.dumps(verify(run)), flush=True)
