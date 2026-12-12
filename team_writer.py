"""A writer pulls only enrolled projects. Never accept a remote shell command."""

import asyncio
import fcntl
import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

import fleet
import team_engine as engine
import team_exchange as ex
import team_store as db


async def retry_empty(row):
    work = row["work"]
    job = work["steps"].get("independent")
    if (
        row["state"] != "paused"
        or row["stop"]
        or row["spec"]["mode"] != "assignment"
        or "status: 429" not in work.get("error", "")
        or not job
        or not job.get("turn")
        or work.get("rejections")
        or job["state"] != "submitted"
    ):
        raise ValueError("Check writer receipt for " + row["id"])
    receipt = await fleet.receipt(job["job"], job["turn"])
    if (
        not receipt.get("requests")
        or receipt.get("workers") != [job["target"]]
        or any(
            receipt.get(k) != 0
            for k in (
                "completed",
                "pending",
                "cc",
                "evaluated",
                "resident",
                "local_disk",
                "host_ram",
                "accepted",
            )
        )
    ):
        raise ValueError("Cannot prove a zero-work rejection")
    with db.database() as con:
        changed = con.execute(
            """UPDATE runs SET state='preview',work=?
          WHERE id=? AND proof=? AND state='paused' AND stop=0 AND work=?""",
            (
                json.dumps({"steps": {}, "rejections": [receipt]}),
                row["id"],
                row["proof"],
                json.dumps(work),
            ),
        )
        if changed.rowcount != 1:
            raise ValueError("Writer journal changed")


async def assignment(home, task, prompt, notify):
    """The writer's local coordinator owns the single paid request, even on restart."""
    rid = "run-" + db.digest([home, task["rid"], task["part"], task["proof"]])[:20]
    price = task["price"]
    target = task["target"]
    spec = {
        "home": db.HOME,
        "origin": home,
        "lead": "local",
        "mode": "assignment",
        "question": prompt,
        "gpu": target,
        "prices": {target: price},
    }
    try:
        row = db.read(rid)
    except ValueError:
        if task["state"] in ("writing", "reconcile"):
            raise ValueError(
                "Missing original paid assignment. Reconcile before retrying."
            )
        if engine.usable(await engine.api("groups"), target)["cc_per_1000"] != price:
            raise ValueError("Approved rate changed")
        row = db.create(spec, rid)
    if row["spec"] != spec:
        raise ValueError("Writer assignment mismatch")
    while True:
        state = await notify("start")
        if state == "writing":
            break
        if state != "busy":
            raise ValueError("Lease lost")
        await asyncio.sleep(2)
    db.approve(rid, row["proof"])
    while True:
        row = db.read(rid)
        if row["state"] == "completed":
            step = row["work"]["steps"]["independent"]
            if row["work"].get("rejections"):
                step["rejections"] = row["work"]["rejections"]
            return step
        if row["state"] == "paused":
            await retry_empty(row)
            await asyncio.sleep(2)
            if await notify("heartbeat") != "writing":
                raise ValueError("Lease lost before retry")
            db.approve(rid, row["proof"])
            continue
        if row["state"] not in db.ACTIVE:
            raise ValueError("Check writer receipt for " + rid)
        await asyncio.sleep(3)


async def work(home, task, notify):
    with tempfile.TemporaryDirectory(dir=db.ROOT) as tmp:
        root = Path(tmp)
        policy = await asyncio.to_thread(ex.checkout, task, root)
        receipt = task["receipt"]
        if not receipt:
            receipt = await assignment(home, task, ex.propose(task, policy), notify)
            state = await notify("proposal", receipt=receipt)
            if state != "testing":
                return
        existing = await asyncio.to_thread(ex.current, task)
        if existing:
            # Lost return acknowledgement. The home still verifies exact contents and tests.
            return await notify("return", sha=existing)
        sha = await asyncio.to_thread(ex.make_commit, task, root, policy, receipt)
        if await notify("heartbeat") != "testing":
            return
        posted = await asyncio.to_thread(ex.send, task, policy, sha)
        await notify("return", sha=posted)


async def poll(project, entry):
    import team

    home = entry["home"]
    task = await team.request(
        home, "pull", project=project, writer=db.HOME, consent=entry["consent"]
    )
    if task is None:
        return False
    if (
        db.digest(task["profile"]) != entry["consent"]
        or task["profile"]["project"] != project
        or db.HOME not in task["profile"]["writers"]
    ):
        raise ValueError("Enrollment has changed")

    async def notify(action, **data):
        return await team.request(
            home,
            action,
            project=project,
            writer=db.HOME,
            rid=task["rid"],
            part=task["part"],
            lease=task["lease"],
            **data,
        )

    future = asyncio.create_task(work(home, task, notify))
    try:
        while not future.done():
            await asyncio.wait({future}, timeout=15)
            if not future.done() and await notify("heartbeat") == "stop":
                rid = (
                    "run-"
                    + db.digest([home, task["rid"], task["part"], task["proof"]])[:20]
                )
                try:
                    db.cancel(rid)
                except ValueError:
                    pass
                return True
        await future
    except (OSError, TimeoutError):
        # A missing reply can follow a successful push. Reconcile on the next lease.
        raise
    except (RuntimeError, ValueError, LookupError, subprocess.SubprocessError) as err:
        if "Cannot reach " in str(err):
            raise
        await notify("return", error=str(err)[:160] or "Writer failed")
    finally:
        if not future.done():
            future.cancel()
            await asyncio.gather(future, return_exceptions=True)
    return True


async def loop(once=False):
    while True:
        busy = False
        for project, entry in db.all_items("subscription").items():
            if entry:
                try:
                    busy = await poll(project, entry) or busy
                except (
                    OSError,
                    ValueError,
                    RuntimeError,
                    LookupError,
                    TimeoutError,
                    subprocess.SubprocessError,
                ) as exc:
                    print(project, type(exc).__name__, file=sys.stderr, flush=True)
        if once:
            return
        if not busy:
            await asyncio.sleep(6)


async def serve(slots):
    await asyncio.gather(*(loop() for _ in range(slots)))


def command(args):
    import team

    slots = getattr(args, "slots", 1)
    if not 1 <= slots <= max(1, len(os.sched_getaffinity(0))):
        raise ValueError("Choose a positive slot count within the local CPU affinity")
    if args.action == "join":
        name = team.project_name(args.project)
        host = team.home(name)
        profile = asyncio.run(
            team.request(host, "profile", writer=db.HOME, project=name)
        )
        ex.check_base(profile)
        db.put("subscription", name, {"home": host, "consent": db.digest(profile)})
        print("Enrolled", name, "at", host, profile["base"])
    elif args.action == "leave":
        db.put("subscription", team.project_name(args.project), None)
    elif args.action in ("once", "run"):
        db.listing(True)
        with (db.ROOT / "writer.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            asyncio.run(loop(True) if args.action == "once" else serve(slots))
    elif args.action == "status":
        print(json.dumps(db.all_items("subscription"), indent=2))
    elif args.action == "install":
        unit = Path.home() / ".config/systemd/user/qtree-writer.service"
        unit.parent.mkdir(parents=True, exist_ok=True)
        if unit.exists() and "Description=qtree pull writer" not in unit.read_text():
            raise ValueError("Existing service belongs to a different installer")
        unit.write_text(f"""[Unit]
Description=qtree pull writer
After=qtree.service

[Service]
ExecStart=%h/.local/bin/qtree writer run --slots {slots}
Restart=on-failure
RestartSec=5
UMask=0077
WorkingDirectory=%h
Environment=PATH=%h/.local/bin:/usr/local/bin:/usr/bin:/bin

[Install]
WantedBy=default.target
""")
        for cmd in (
            ["daemon-reload"],
            ["enable", "--now", "qtree-writer.service"],
            ["restart", "qtree-writer.service"],
        ):
            subprocess.run(["systemctl", "--user", *cmd], check=True)
