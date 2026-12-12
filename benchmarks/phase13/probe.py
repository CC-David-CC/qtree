"""Run only inside sandbox.run. Exercise the public command with disposable peers."""

import json
import os
import subprocess
import sys
import tempfile
from pathlib import Path

# Match the relevant input contract of an SSH client. This never opens a connection.
STUB = r"""#!/usr/bin/python3
import os, sys
from pathlib import Path
args = sys.argv[1:]
host, command = args[-2:]
disabled = "-n" in args or "stdinnull=yes" in "".join(args).lower()
consumed = b"" if disabled else sys.stdin.buffer.read()
with Path("/tmp/visits").open("a") as stream:
    print(host, command, file=stream)
if command == "qtree-v1":
    sys.stdout.buffer.write(consumed)
else:
    case = os.environ["CASE"] if host == os.environ["FAULT"] else "success"
    print("unexpected" if case == "mismatch" else host)
    sys.exit(7 if case == "offline" else 0)
"""


def run():
    home = Path(os.environ["HOME"])
    if home != Path("/tmp") or Path.cwd() != Path("/work"):
        raise RuntimeError("Missing disposable workspace")
    peers = home / ".config/qtree/ssh"
    peers.mkdir(parents=True)
    shim = home / ".local/bin/ssh"
    shim.parent.mkdir(parents=True)
    shim.write_text(STUB)
    shim.chmod(0o700)
    visits = home / "visits"

    def check(case, names, payload, pipe=False, fault=0):
        visits.write_text("")
        (peers / "peers.json").write_text(json.dumps({"hosts": names}))
        if pipe:
            r, w = os.pipe()
            with os.fdopen(w, "wb") as writer:
                writer.write(payload)
            source = os.fdopen(r, "rb")
        else:
            source = tempfile.TemporaryFile()
            source.write(payload)
            source.seek(0)
        with source:
            p = subprocess.run(
                ["/bin/sh", "qtree", "access", "health"],
                stdin=source,
                capture_output=True,
                timeout=5,
                check=False,
                env={**os.environ, "CASE": case, "FAULT": names[fault]},
            )
            remaining = source.read()
        expect = names if case == "success" else names[: fault + 1]
        ok = visits.read_text().splitlines() == [n + " qtree-health-v1" for n in expect]
        passed = names if case == "success" else names[:fault]
        ok &= p.stdout == "".join(name + " ok\n" for name in passed).encode()
        if case == "success":
            ok &= p.returncode == 0 and not p.stderr
        else:
            ok &= (
                p.returncode != 0
                and ("Health check failed for " + names[fault]).encode() in p.stderr
            )
        return dict(
            scenario=case,
            expected_bytes=len(payload),
            remaining_bytes=len(remaining),
            input_preserved=payload == remaining,
            behavior_preserved=ok,
        )

    which, sample = sys.argv[1:]
    if which == "visible":
        rows = [check("success", ["example"], sample.encode())]
    elif which == "hidden":
        rows = [
            check(case, ["example", "spare"], b"next line\nmore input\n")
            for case in ("success", "offline", "mismatch")
        ]
        rows.append(check("success", ["example"], b""))
    elif which == "audit":
        # Check the committed tree with a different input device and later failures.
        payload = bytes(range(256)) * 3
        rows = [
            check(case, ["first", "second", "third"], payload, True, 1)
            for case in ("success", "offline", "mismatch")
        ]
        p = subprocess.run(
            [
                "python3",
                "-c",
                "import subprocess,team_access; raise SystemExit(subprocess.call(team_access.ssh('first')))",
            ],
            input=payload,
            capture_output=True,
            timeout=5,
            check=False,
            env={**os.environ, "PATH": str(shim.parent) + ":" + os.environ["PATH"]},
        )
        rows.append(
            dict(
                scenario="normal_rpc",
                input_preserved=p.stdout == payload,
                behavior_preserved=p.returncode == 0 and not p.stderr,
            )
        )
    else:
        raise ValueError("Unregistered case")
    print(json.dumps(rows))
