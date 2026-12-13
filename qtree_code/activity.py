"""Read-only local inventory. A remote caller cannot select a PID, path or RPC."""

import asyncio
import json
import os
import re
import stat
import subprocess
import sys
from pathlib import Path
from uuid import UUID


def processes():
    sockets = {}
    for line in Path("/proc/net/unix").read_text(errors="replace").splitlines():
        fields = line.split(maxsplit=7)
        if (
            len(fields) == 8
            and fields[3:5] == ["00010000", "0001"]
            and fields[7].startswith("/")
        ):
            sockets[fields[6]] = fields[7]
    for p in Path("/proc").glob("[0-9]*"):
        try:
            if (
                p.stat().st_uid != os.getuid()
                or (p / "comm").read_text().strip() != "codex"
            ):
                continue
            exe = str((p / "exe").readlink())
            if Path(exe.removesuffix(" (deleted)")).name != "codex":
                continue
            argv = (p / "cmdline").read_bytes().split(b"\0")
            service = b"app-server" in argv[1:] and (
                b"--listen" in argv or argv[1:2] == [b"app-server"]
            )
            if service and argv[2:3] == [b"daemon"]:
                continue
            paths = []
            if service:
                for fd in (p / "fd").iterdir():
                    try:
                        match = re.fullmatch(r"socket:\[(\d+)\]", str(fd.readlink()))
                        if match and match[1] in sockets:
                            path = Path(sockets[match[1]])
                            meta = path.lstat()
                            if meta.st_uid == os.getuid() and stat.S_ISSOCK(
                                meta.st_mode
                            ):
                                paths.append(str(path))
                    except OSError:
                        continue
            yield dict(
                pid=int(p.name),
                kind="Qcodex" if "/qcodex/" in exe else "Codex",
                transport="unix" if paths else "private" if service else "client",
                socket=paths[0] if len(paths) == 1 else None,
            )
        except OSError:
            continue


async def observe(server, visit=None):
    wheel = (
        Path.home() / ".local/share/qtree-tools/desk/websockets-15.0.1-py3-none-any.whl"
    )
    if wheel.is_file():
        import hashlib

        if (
            hashlib.sha256(wheel.read_bytes()).hexdigest()
            != "f7a866fbc1e97b5c617ee4116daaa09b722101d4a3c170c787450ba409f9736f"
        ):
            raise ValueError("Unexpected monitoring library")
        if str(wheel) not in sys.path:
            sys.path.insert(0, str(wheel))
    from websockets.asyncio.client import unix_connect

    async with unix_connect(
        path=server["socket"], open_timeout=2, close_timeout=0.2, max_size=2**20
    ) as conn:

        async def rpc(i, method, params):
            await conn.send(json.dumps(dict(id=i, method=method, params=params)))
            for _ in range(32):
                msg = json.loads(await conn.recv())
                if msg.get("id") == i and "method" not in msg:
                    return msg["result"]
            raise ValueError("No reply")

        await rpc(
            1, "initialize", dict(clientInfo=dict(name="qtree_desk", version="1"))
        )
        await conn.send(json.dumps(dict(method="initialized")))
        if visit is not None:
            return await visit(rpc)
        result = await rpc(2, "thread/loaded/list", dict(limit=48))
        rows = []
        for i, tid in enumerate(result["data"][:48], 3):
            if str(UUID(tid)) != tid:
                raise ValueError("Unknown session ID")
            state = "unknown"
            flags = []
            try:
                meta = await rpc(
                    i, "thread/read", dict(threadId=tid, includeTurns=False)
                )
                status = meta["thread"]["status"]
                if status["type"] in ("active", "idle", "systemError", "notLoaded"):
                    state = status["type"]
                flags = [
                    x
                    for x in status.get("activeFlags", [])
                    if x in ("waitingOnApproval", "waitingOnUserInput")
                ]
            except (KeyError, ValueError, TypeError):
                pass
            rows.append(dict(id=tid[:8], state=state, flags=flags))
        return dict(
            threads=rows, more=bool(result.get("nextCursor")), state="responding"
        )


async def probe(row):
    result = {k: row[k] for k in ("pid", "kind", "transport")}
    result.update(state="unobserved", threads=None)
    if row["socket"]:
        for app in ("codex", "qcodex"):
            if Path(
                f"/run/user/{os.getuid()}/qtree-desk-{app}/app.sock"
            ).resolve() == Path(row["socket"]):
                result["managed"] = app
        try:
            result.update(await asyncio.wait_for(observe(row), 4))
        except (
            ImportError,
            OSError,
            ValueError,
            KeyError,
            TypeError,
            RuntimeError,
            TimeoutError,
        ):
            result["state"] = "unavailable"
        except Exception:  # noqa: BLE001 - isolate third-party protocol errors
            # Protocol failures must not expose a response, address or transcript.
            result["state"] = "unavailable"
    return result


async def collect():
    return await asyncio.gather(*(probe(row) for row in processes()))


def local_processes():
    interpreter = Path.home() / ".local/share/qcodex/venv/bin/python"
    command = [
        str(interpreter) if interpreter.is_file() else sys.executable,
        "-I",
        __file__,
    ]
    p = subprocess.run(
        command, stdin=subprocess.DEVNULL, capture_output=True, timeout=7, check=True
    )
    return json.loads(p.stdout)


def inventory():
    import team_store as db
    import team_workflows as api
    from qtree_flow import Journal

    from . import managed, resources

    services = {}
    for unit in ("qtree", "qtree-writer"):
        check = subprocess.run(
            ["systemctl", "--user", "is-active", unit],
            capture_output=True,
            env=managed.ENV,
            timeout=3,
            check=False,
            text=True,
        )
        services[unit] = (
            check.stdout.strip()
            if check.stdout.strip() in ("active", "inactive", "failed", "activating")
            else "unknown"
        )
    jobs = []
    if (api.directory() / "workflows.sqlite").exists():
        with Journal(api.directory()) as j:
            for row in j.db.execute(
                "SELECT rid,project,state,charged,reserved FROM runs WHERE state IN ('queued','running','settling','paused') ORDER BY updated DESC LIMIT 50"
            ):
                jobs.append(dict(row))
    return dict(
        host=db.HOME,
        processes=local_processes(),
        services=services,
        jobs=jobs,
        resources=resources.usage(),
        managed=[managed.describe(kind) for kind in managed.KINDS],
    )


if __name__ == "__main__":
    print(json.dumps(asyncio.run(collect())))
