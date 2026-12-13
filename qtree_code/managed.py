"""Only control transient, private, user-owned qtree desk units."""

import os
import shutil
import subprocess
import time
from pathlib import Path

from qtree_harness.registry import keys

KINDS = ("codex", "qcodex")
RUNTIME = Path("/run/user") / str(os.getuid())
ENV = {
    **os.environ,
    "XDG_RUNTIME_DIR": str(RUNTIME),
    "PATH": f"{Path.home()}/.local/bin:/usr/local/bin:/usr/bin:/bin",
}


def command(argv, timeout=6):
    return subprocess.run(
        argv,
        env=ENV,
        timeout=timeout,
        stdin=-3,
        capture_output=True,
        text=True,
        check=False,
    )


def identifiers(kind):
    if kind not in KINDS:
        raise ValueError("Select Codex or Qcodex")
    unit = "qtree-desk-" + kind
    return unit, "qtree desk managed " + kind, RUNTIME / unit / "app.sock"


def describe(kind):
    unit, description, path = identifiers(kind)
    output = command(
        [
            "systemctl",
            "--user",
            "show",
            unit + ".service",
            "--property=LoadState,ActiveState,Description,Transient,InvocationID,MainPID",
        ]
    )
    fields = dict(
        line.split("=", 1) for line in output.stdout.splitlines() if "=" in line
    )
    state = "unknown"
    if fields.get("LoadState") == "not-found":
        state = "off" if shutil.which(kind, path=ENV["PATH"]) else "missing"
    elif (
        fields.get("Transient") == "yes"
        and fields.get("Description") == description
        and fields.get("InvocationID")
    ):
        state = fields["ActiveState"]
    return dict(
        kind=kind,
        state=state,
        instance=fields.get("InvocationID", ""),
        pid=int(fields.get("MainPID", 0)),
        socket="unix://" + str(path) if state == "active" else None,
    )


def control(data):
    from .copies import lock

    with lock("desk-local"):
        return _control(data)


def _control(data):

    keys(data, ["kind", "action", "instance"])
    kind = data["kind"]
    unit, description, path = identifiers(kind)
    current = describe(kind)
    if current["instance"] != data["instance"]:
        raise ValueError("Server changed. Refresh the fleet first.")
    if data["action"] == "start" and current["state"] == "off":
        if path.exists() or path.is_symlink() or path.parent.is_symlink():
            raise ValueError("Reserved server path is occupied")
        binary = shutil.which(kind, path=ENV["PATH"])
        result = command(
            [
                "systemd-run",
                "--user",
                "--quiet",
                "--collect",
                "--unit=" + unit,
                "--description=" + description,
                "--property=RuntimeDirectory=" + unit,
                "--property=RuntimeDirectoryMode=0700",
                "--property=UMask=0077",
                "--property=WorkingDirectory=" + str(Path.home()),
                "--setenv=PATH=" + ENV["PATH"],
                binary,
                "app-server",
                "--listen",
                "unix://" + str(path),
            ]
        )
        if result.returncode:
            raise ValueError("Could not start the managed service")
        for _ in range(50):
            if path.is_socket():
                break
            time.sleep(0.2)
        if not path.is_socket():
            raise ValueError(
                "Server socket unavailable. Inspect the managed user service."
            )
    elif data["action"] == "stop" and current["state"] == "active":
        if not can_stop(kind, current["instance"]):
            raise ValueError(
                "Stop refused. The server has loaded sessions or cannot confirm it is empty."
            )
        if describe(kind) != current:
            raise ValueError("Server changed during the check")
        if command(
            ["systemctl", "--user", "stop", unit + ".service"], timeout=20
        ).returncode:
            raise ValueError("Stop not confirmed. Refresh the fleet.")
    else:
        raise ValueError("This managed server cannot perform that action")
    return describe(kind)


async def seat(action, rid, project, kind, instance, workspace):
    """Create an empty read-only job thread, without starting a model turn."""
    import asyncio
    import json
    from uuid import UUID

    import team_store as db

    from . import activity

    now = describe(kind)
    key = kind + "-" + rid
    record = db.get("desk-seat", key)
    if now["state"] != "active" or now["instance"] != instance:
        if (
            action in ("idle", "detach")
            and now["state"] in ("off", "active")
            and record
            and record["instance"] == instance
        ):
            # systemd confirms the previous instance is gone. Never call its replacement.
            if action == "detach":
                db.put("desk-seat", key, dict(record, active=False))
            return dict(state="retired")
        raise ValueError(
            "Managed server changed. Release its assignment or select a running server."
        )
    if record and record["instance"] != instance:
        record = None
    base = db.ROOT / "seats"
    root = base / key
    if root.resolve() != root:
        raise ValueError("Invalid seat location")
    root.mkdir(mode=0o700, parents=True, exist_ok=True)
    path = root / "job.json"
    previous = record.get("thread") if record else None

    async def visit(rpc):
        ids = await rpc(2, "thread/loaded/list", dict(limit=48))
        if ids.get("nextCursor"):
            raise ValueError("Server has too many loaded threads")
        if previous in ids["data"]:
            tid = previous
        elif action == "bind":
            response = await rpc(
                3,
                "thread/start",
                dict(
                    ephemeral=True,
                    cwd=str(root),
                    sandbox="read-only",
                    approvalPolicy="never",
                    developerInstructions="Read-only qtree job. The tested placement is in job.json. No permissions to change workflow state or run an installation.",
                ),
            )
            tid = str(UUID(response["thread"]["id"]))
            if response["sandbox"]["type"] != "readOnly":
                raise ValueError("Expected a read-only server session")
        elif previous and record["active"]:
            # The server has conclusively unloaded this ephemeral thread.
            return previous
        else:
            raise ValueError("Server lost the assigned thread. Bind a fresh server.")
        t = (await rpc(4, "thread/read", dict(threadId=tid, includeTurns=False)))[
            "thread"
        ]
        if t["status"]["type"] != "idle" or not t["ephemeral"] or t["cwd"] != str(root):
            raise ValueError(
                "Active, unfamiliar or unavailable session. Wait for a safe handoff."
            )
        return tid

    try:
        tid = await asyncio.wait_for(
            activity.observe(dict(socket=now["socket"][7:]), visit), 15
        )
    except ValueError:
        raise
    except Exception:  # noqa: BLE001 - do not expose server protocol data
        raise ValueError("The managed server could not verify its job thread") from None
    if now != describe(kind):
        raise ValueError("Server restarted during handoff")
    if action == "bind":
        import tempfile

        payload = dict(project=project, run=rid, workspace=workspace)
        with tempfile.NamedTemporaryFile(mode="w", dir=root, delete=False) as stream:
            json.dump(payload, stream)
        Path(stream.name).replace(path)
        db.put(
            "desk-seat",
            key,
            dict(instance=instance, thread=tid, used=time.time(), active=True),
        )
    elif action == "detach":
        db.put("desk-seat", key, dict(record, active=False))
        path.unlink(missing_ok=True)
    return dict(
        host=db.HOME,
        kind=kind,
        instance=instance,
        thread=tid,
        folder=str(root),
        socket=now["socket"],
    )


def can_stop(kind, instance):
    """Only empty units or our own inactive, idle, disposable threads."""
    import asyncio

    import team_store as db

    from .activity import observe

    records = [
        r for r in db.all_items("desk-seat").values() if r["instance"] == instance
    ]
    if any(r["active"] for r in records):
        return False
    owned = {r["thread"] for r in records}

    async def visit(rpc):
        result = await rpc(2, "thread/loaded/list", dict(limit=48))
        if result.get("nextCursor") or not set(result["data"]) <= owned:
            return False
        for i, tid in enumerate(result["data"], 3):
            meta = await rpc(i, "thread/read", dict(threadId=tid, includeTurns=False))
            if (
                not meta["thread"]["ephemeral"]
                or meta["thread"]["status"]["type"] != "idle"
            ):
                return False
        return True

    try:
        return asyncio.run(
            asyncio.wait_for(observe(dict(socket=str(identifiers(kind)[2])), visit), 6)
        )
    except Exception:  # noqa: BLE001 - never stop on an inconclusive probe
        return False
