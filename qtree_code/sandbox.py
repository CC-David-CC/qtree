"""One disposable, networkless filesystem per check or analysis pass."""

from __future__ import annotations

import hashlib
import re
import subprocess
import tempfile
from pathlib import Path

TOOLS = Path.home() / ".local/share/qtree-tools/v1"
RUST = Path.home() / ".rustup/toolchains/1.95.0-x86_64-unknown-linux-gnu"
SITE = "/tools/venv/lib/python3.14/site-packages"


def path_ok(path):
    return (
        isinstance(path, str)
        and len(path) < 300
        and all(
            re.fullmatch(r"[A-Za-z0-9_][A-Za-z0-9_.+-]*", p) for p in path.split("/")
        )
        and not path.lower().endswith(
            (".key", ".pem", ".pfx", "auth.json", "credentials.json")
        )
    )


def run(files, argv, *, timeout=120, tools=TOOLS, rust=RUST, cap=8 << 20):
    """No checkout, settings, .git, SSH, credentials, device or network mounts."""
    if not argv or not all(isinstance(x, str) and x for x in argv):
        raise ValueError("Use a registered command")
    with (
        tempfile.TemporaryDirectory() as tmp,
        tempfile.TemporaryFile() as out,
        tempfile.TemporaryFile() as err,
    ):
        for name, body in files.items():
            if not path_ok(name):
                raise ValueError("Unsafe snapshot path")
            p = Path(tmp, name)
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(body.encode() if isinstance(body, str) else body)
        cmd = [
            "bwrap",
            "--unshare-all",
            "--die-with-parent",
            "--new-session",
            "--clearenv",
            "--proc",
            "/proc",
            "--dev",
            "/dev",
            "--tmpfs",
            "/tmp",
            "--bind",
            tmp,
            "/work",
            "--chdir",
            "/work",
        ]
        for src, dst in [
            (Path("/" + x), "/" + x) for x in ("usr", "bin", "lib", "lib64", "sbin")
        ] + [
            (tools, "/tools"),
            (rust, "/rust"),
            (Path(__file__).parent, "/controller"),
        ]:
            if src.is_dir():
                cmd += ["--ro-bind", str(src), dst]
        for key, value in dict(
            PATH=SITE
            + "/nodejs_wheel/bin:/rust/bin:/tools/clang/usr/lib/llvm-21/bin:/usr/bin:/bin",
            HOME="/tmp",
            TMPDIR="/tmp",
            LANG="C.UTF-8",
            PYTHONDONTWRITEBYTECODE="1",
            CARGO_NET_OFFLINE="true",
            PYTHONPATH=SITE,
            LD_LIBRARY_PATH="/tools/clang/usr/lib/x86_64-linux-gnu",
            RAYON_NUM_THREADS="2",
        ).items():
            cmd += ["--setenv", key, value]
        cmd += [
            "--",
            "/usr/bin/prlimit",
            "--cpu=100",
            "--fsize=134217728",
            "--nofile=512",
            "--nproc=512",
            "--core=0",
            "--",
            *argv,
        ]
        try:
            p = subprocess.run(
                cmd,
                check=False,
                stdin=subprocess.DEVNULL,
                stdout=out,
                stderr=err,
                timeout=timeout,
            )
        except subprocess.TimeoutExpired as exc:
            raise ValueError("Isolated check timed out") from exc
        out.seek(0)
        err.seek(0)
        a, b = out.read(cap + 1), err.read(cap + 1)
        if max(len(a), len(b)) > cap:
            raise ValueError("Isolated output limit")
        return p.returncode, a.decode(errors="replace"), b.decode(errors="replace")


def check(files, argv, marker=None):
    status, out, err = run(files, argv)
    text = out + "\n" + err
    counts = re.findall(r"Ran (\d+) tests? in ", text)
    unittest = "unittest" in argv
    ok = status == 0 and (
        not unittest
        or bool(
            counts and int(counts[-1]) and re.search(r"^OK\s*$", text, re.MULTILINE)
        )
    )
    if marker:
        reproduced = status == 1 and marker in text
    else:
        reproduced = bool(
            status == 1
            and unittest
            and "AssertionError" in text
            and re.search(r"^FAILED \(failures=\d+\)\s*$", text, re.MULTILINE)
        )
    return dict(
        command=argv,
        exit=status,
        passed=ok,
        reproduced=reproduced,
        tests=int(counts[-1]) if counts else None,
        output_sha256=hashlib.sha256(text.encode()).hexdigest(),
    )
