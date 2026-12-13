"""Explore an approved revision or preview an explicitly selected project workflow."""

import argparse
import asyncio
import json
import sys
from pathlib import Path

from qtree_code import flow, service, work
from qtree_harness.registry import strict_json


def main():
    p = argparse.ArgumentParser(prog="qtree code", description=__doc__)
    p.add_argument("--project", required=True)
    sub = p.add_subparsers(dest="action", required=True)
    parent = sub.add_parser("parent")
    parent.add_argument("gpu")
    parent.add_argument("--source", action="append")
    parent.add_argument("--base-run")
    parent.add_argument("--approve", nargs=2, metavar=("RUN", "PROOF"))
    sub.add_parser("register").add_argument("profile", type=Path)
    q = sub.add_parser("map")
    q.add_argument("kind", nargs="?", default="summary")
    q.add_argument("--params", type=strict_json, default={})
    q.add_argument("--run", dest="rid")
    q = sub.add_parser("view")
    q.add_argument("--run", dest="rid")
    q.add_argument("--no-open", action="store_true")
    sub.add_parser("submit").add_argument("edits", type=Path)
    sub.add_parser("install").add_argument("source_run")
    for name in flow.KINDS:
        q = sub.add_parser(name)
        q.add_argument("brief")
        q.add_argument("--lab", action="store_true")
        q.add_argument("--base-run")
        q.add_argument("--compare-run")
        q.add_argument("--part")
        q.add_argument("--workers", nargs="+")
        if name == "build":
            q.add_argument("--auto", action="store_true", default=None)
        q.add_argument("--serial", action="store_true")
        q.add_argument("--max-cc", type=int)
        q.add_argument("--external", action="store_true")
    for name in (
        "list",
        "approve",
        "status",
        "confirm",
        "audit",
        "replay",
        "inspect",
        "cancel",
        "pause",
        "resume",
    ):
        q = sub.add_parser(name)
        if name != "list":
            q.add_argument("rid")
        if name in ("approve", "confirm"):
            q.add_argument("proof")
        if name == "confirm":
            q.add_argument("key")
            q.add_argument("decision", choices=("yes", "no", "A", "B"))
        if name == "audit":
            q.add_argument("--live", action="store_true")
    args = {k: v for k, v in vars(p.parse_args()).items() if v is not None}
    project = args.pop("project")
    op = args.pop("action")
    if op == "parent":
        from qtree_code.parent import prepare

        return prepare(project, **args)
    if op == "register":
        return work.register(project, strict_json(args["profile"].read_text()))
    if op == "view":
        from qtree_code.viewer import serve

        return serve(project, **args)
    if op == "map":
        return asyncio.run(
            service.query(project, args["kind"], rid=args.get("rid"), **args["params"])
        )
    if op == "submit":
        code = strict_json(args["edits"].read_text())
        if (
            not isinstance(code, dict)
            or code.get("kind") not in ("fix", "build")
            or "mode" in code
        ):
            raise ValueError("Submit a fix or build with a base and exact edits")
        return asyncio.run(
            service.request(project, "preview", code=dict(code, mode="supervised"))
        )
    if op == "install":
        return asyncio.run(
            service.request(
                project,
                "preview",
                code=dict(kind="install", source_run=args["source_run"]),
            )
        )
    if op in flow.KINDS:
        lab = args.pop("lab")
        if not lab and op in ("fix", "build"):
            raise ValueError(
                "Use submit FILE for exact edits or --lab for model-written changes"
            )
        return asyncio.run(
            service.preview(project, op, mode="lab" if lab else "supervised", **args)
        )
    if op == "confirm":
        op = "signal"
        decision = args.pop("decision")
        if (decision in ("A", "B")) != (args["key"] == "planChoice"):
            raise ValueError(
                "Use A or B for planChoice, yes or no for other confirmations"
            )
        args["value"] = decision in ("yes", "A")
    return asyncio.run(service.request(project, op, **args))


if __name__ == "__main__":
    try:
        result = main()
        if result is not None:
            print(json.dumps(result, ensure_ascii=False))
    except (ValueError, OSError, KeyError, RuntimeError) as ex:
        sys.exit(str(ex))
