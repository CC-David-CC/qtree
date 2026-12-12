"""Operator-only hardware proof for the addition recipe. No real work by default."""

import argparse
import asyncio
import json
import os
import resource
import subprocess
import sys
import tempfile
from pathlib import Path

from qtree_flow import Engine, Journal, webos
from qtree_flow.audit import audit

from .core import Harness
from .live import connect
from .registry import Registry
from .releases import Releases
from .replay import replay

KEY = "addition@1"
PAIR = {"a": 6, "b": 11}
SETUP = "This is a series of independent arithmetic exercises. For each question, reply only with the integer result, without any explanation. For this setup message reply with 1."


async def constrained():
    # Child process limits are deliberately not applied to the operator or the service.
    resource.setrlimit(resource.RLIMIT_AS, (256 << 20, 256 << 20))
    resource.setrlimit(resource.RLIMIT_FSIZE, (2 << 20, 2 << 20))
    with tempfile.TemporaryDirectory() as directory:
        h = Harness(directory)
        row = h.preview("verify", PAIR, explicit=KEY)
        rid = row["rid"]
        h.approve(rid, row["proof"])
        await h.run(rid)
        with Journal(directory) as j:
            result = replay(j, rid)
            if result["value"] != 17 or result["accounting"]["charged"]:
                raise RuntimeError("Constrained proof failed")
            return dict(
                status=result["status"],
                max_address_mib=256,
                max_file_mib=2,
                peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                bytes=sum(f.stat().st_size for f in Path(directory).iterdir()),
            )


async def parent(q, directory, group):
    spec = dict(
        schema=1,
        name="arithmetic-parent",
        version=1,
        budget_cc=500,
        root=dict(
            op="task",
            use="generate",
            max_cc=500,
            input=dict(prompt=SETUP, max_tokens=8),
        ),
    )
    with Engine(directory, workers=[group], actions={"generate": webos.action(q)}) as e:
        row = await e.execute(spec)
        rid = row["rid"]
        if (
            row["state"] != "completed"
            or audit(e.j, rid, usage=q.turn_usage)["matched_turns"] != 1
        ):
            raise RuntimeError("Parent not confirmed. Inspect the journal.")
        cp = e.inspect(rid)["attempts"][0]["checkpoint"]
        quote = q.chat_cache(cp["thread"], "quote-cpu", target=group.id[:-3] + "cpu")
        if quote["turn"] != cp["turn"] or cp["answer"] != "1":
            raise RuntimeError("Unexpected parent")
        return dict(
            thread=cp["thread"],
            turn=cp["turn"],
            prompt=SETUP,
            answer=cp["answer"],
            quote=quote["quote"],
        ), row["charged"]


async def start(h, pair, interrupt=False):
    row = h.preview("verify", pair, explicit=KEY)
    if row.get("budget") != 3000:
        raise RuntimeError("Unexpected budget or no matching recipe")
    rid = row["rid"]
    h.approve(rid, row["proof"])
    if interrupt:
        execute = h.action.execute

        def stop(call, data):
            value = execute(call, data)
            if value.success:
                os._exit(91)
            return value

        h.action.execute = stop
    await h.run(rid)
    return rid


async def restart(directory, group):
    proc = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        "qtree_harness.prove",
        "--paid",
        "--child",
        str(directory),
        group,
    )
    if await proc.wait() != 91:
        raise RuntimeError("Fault not observed")
    with Journal(directory) as j:
        (rid,) = next(j.db.execute("SELECT rid FROM runs"))
        if j.run(rid)["reserved"] != 500 or len(j.unsettled(rid)) != 1:
            raise RuntimeError("Missing pre-crash reservation")
    h = connect(directory, [group])
    await h.run(rid)
    return rid


async def matrix(directory, hosts):
    if len(set(hosts)) != 3:
        raise ValueError("Select three different hosts")
    q = webos.launcher()
    registry = {w.id: w for w in webos.discover(q, include_readers=True)}
    g = [f"qwen4-{h}-gpu" for h in hosts]
    c = [f"qwen4-{h}-cpu" for h in hosts]
    if not set(g + c) <= registry.keys():
        raise ValueError("Require eligible CPU/GPU pairs")
    directory.mkdir(mode=0o700, parents=True, exist_ok=False)
    parents = {}
    setup = 0
    for gpu, cpu in zip(g, c):
        parents[cpu], fee = await parent(q, directory / "setup", registry[gpu])
        setup += fee
    runs = []
    for index, groups in enumerate(
        ([c[0]], [g[1]], [c[1], c[2]], [g[0], g[2]], [c[1], g[0]])
    ):
        folder = directory / str(index)
        h = connect(
            folder, groups, parents={k: parents[k] for k in groups if k in parents}
        )
        rid = await start(h, PAIR)
        if h.result(rid)["value"] != 17:
            raise RuntimeError(f"Inspect journal {index}. No automatic resubmission.")
        runs.append((folder, rid))
    folder = directory / "restart"
    runs.append((folder, await restart(folder, g[0])))
    ledger = Releases(directory / "releases")
    ledger.draft(Registry().items[KEY])
    for _ in range(5):
        await ledger.advance(KEY, runs=runs)
    result = ledger.export(KEY)
    (directory / "qualified-addition.json").write_text(
        json.dumps(result, indent=2) + "\n"
    )
    return dict(
        setup_cc=setup, measurements=result["evidence"]["live"], state="qualified"
    )


async def main():
    p = argparse.ArgumentParser(
        description="Without --paid run only a resource-limited Python check."
    )
    p.add_argument(
        "--paid",
        action="store_true",
        help="Approve 3 synthetic GPU parents at up to 500 CC each and 6 runs at up to 3,000 CC each",
    )
    p.add_argument("--directory", type=Path)
    p.add_argument("--hosts", nargs=3)
    p.add_argument("--child", nargs=2, help=argparse.SUPPRESS)
    p.add_argument("--limited", action="store_true", help=argparse.SUPPRESS)
    args = p.parse_args()
    if args.limited:
        return await constrained()
    if args.child and args.paid:
        path, group = args.child
        Path(path).mkdir(mode=0o700, exist_ok=False)
        await start(connect(path, [group]), dict(a=9, b=22), True)
        raise RuntimeError("Interrupt failed")
    if args.paid:
        if not args.directory or not args.hosts:
            p.error("Use a fresh --directory and three --hosts")
        return await matrix(args.directory, args.hosts)
    if args.hosts or args.child:
        p.error("Live proof requires --paid")
    return json.loads(
        subprocess.check_output(
            [sys.executable, "-m", "qtree_harness.prove", "--limited"]
        )
    )


if __name__ == "__main__":
    os.umask(0o077)
    print(json.dumps(asyncio.run(main())))
