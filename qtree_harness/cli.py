"""Operator lifecycle, offline lab and application client."""

import argparse
import asyncio
import json
import sys
from pathlib import Path

from .bench import benchmark, compare
from .registry import Registry, strict_json
from .releases import Releases
from .service import request


async def main():
    from team_workflows import directory

    parser = argparse.ArgumentParser(prog="qtree harness")
    parser.add_argument("--project")
    sub = parser.add_subparsers(dest="op", required=True)
    for op in (
        "plan",
        "preview",
        "catalog",
        "explain",
        "status",
        "inspect",
        "approve",
        "replay",
        "pause",
        "resume",
        "cancel",
        "signal",
    ):
        cmd = sub.add_parser(op)
        if op in ("plan", "preview"):
            cmd.add_argument(
                "harness",
                type=strict_json,
                help="JSON request with category and inputs",
            )
        elif op == "explain":
            cmd.add_argument("key")
        elif op != "catalog":
            cmd.add_argument("rid")
            if op == "approve":
                cmd.add_argument("proof")
            if op == "signal":
                cmd.add_argument("key")
                cmd.add_argument("value", type=strict_json)
    b = sub.add_parser("benchmark")
    b.add_argument(
        "--split", choices=["development", "qualification"], default="development"
    )
    b.add_argument("--directory", type=Path)
    b.add_argument("--workflow")
    c = sub.add_parser("compare")
    c.add_argument("variants", type=strict_json)
    c.add_argument("--workflow", default="addition@1")
    admin = sub.add_parser("release")
    admin.add_argument(
        "change",
        choices=["history", "draft", "advance", "rollback", "deprecate", "export"],
    )
    admin.add_argument("--key")
    admin.add_argument("--recipe", type=Path)
    admin.add_argument("--policy", type=Path)
    admin.add_argument("--proof")
    admin.add_argument("--live", nargs=2, action="append", metavar=("DIRECTORY", "RUN"))
    args = vars(parser.parse_args())
    op = args.pop("op")
    if op in ("benchmark", "compare", "release") and args["project"]:
        parser.error("Lab and release operations are local to the operator")
    if op == "benchmark":
        recipe = Registry().items[args["workflow"]] if args["workflow"] else None
        return await benchmark(
            args["split"], recipe=recipe, directory=args["directory"]
        )
    if op == "compare":
        return await compare(
            args["variants"], recipe=Registry().items[args["workflow"]]
        )
    if op == "release":
        releases = Releases(directory())
        key = args["key"]
        change = args["change"]
        if change == "history":
            return releases.history()
        if change == "draft":
            recipe = (
                strict_json(args["recipe"].read_text())
                if args["recipe"]
                else Registry().items[key]
            )
            return releases.draft(
                recipe,
                strict_json(args["policy"].read_text()) if args["policy"] else None,
            )
        if change == "advance":
            return await releases.advance(
                key, runs=args["live"] or [], approve=args["proof"]
            )
        if change == "export":
            return releases.export(key)
        return releases.change(key, change, args["proof"])
    return await request(op, **args)


def cli():
    try:
        print(json.dumps(asyncio.run(main()), ensure_ascii=False))
    except (KeyError, ValueError, TypeError, RuntimeError, OSError) as exc:
        sys.exit(str(exc))
