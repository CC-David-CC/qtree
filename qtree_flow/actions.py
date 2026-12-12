"""Explicitly trusted local operations. A workflow supplies data, never executable code."""

from __future__ import annotations

import asyncio
import inspect
import json
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

from .policies import canonical, integer


class Unconfirmed(Exception):
    """The adapter cannot prove what happened after dispatch."""


class Refused(Exception):
    """Proven failure before doing any billable or irreversible work."""


@dataclass
class Output:
    value: object = None
    receipt: dict = field(default_factory=dict)
    info: dict = field(default_factory=dict)
    success: bool = True
    event: str | None = None


@dataclass
class Call:
    id: str
    run: str
    path: str
    ordinal: int
    worker: object
    ceiling: int
    deadline: float | None
    checkpoint: object
    save: Callable

    def mark(self, **values):
        self.checkpoint = {**(self.checkpoint or {}), **values}
        self.save(self.checkpoint)


async def invoke(fn, *args):
    if inspect.iscoroutinefunction(fn):
        return await fn(*args)
    result = await asyncio.to_thread(fn, *args)
    if inspect.isawaitable(result):
        return await result
    return result


@dataclass
class Action:
    execute: Callable
    capability: str = "local"
    quote: Callable = lambda worker, data: 0
    recover: Callable | None = None
    repeatable: bool = False
    version: str = "1"
    description: str = ""
    simulated: Callable | None = None
    bounded: bool = False
    external_billing: bool = False

    def cost(self, worker, data):
        return integer(self.quote(worker, data))

    def public(self):
        return dict(
            capability=self.capability,
            version=self.version,
            repeatable=self.repeatable,
            description=self.description,
            can_recover=self.recover is not None,
            **({"bounded": True} if self.bounded else {}),
            **({"external_billing": True} if self.external_billing else {}),
        )


def command(argv, cwd, *, tests=False, timeout=120, repeatable=False):
    """Operator-selected fixed argv and cwd. No shell interpolation."""
    from .policies import digest

    if (
        not isinstance(argv, (list, tuple))
        or not argv
        or not all(isinstance(s, str) for s in argv)
    ):
        raise ValueError("Supply fixed arguments")
    folder = Path(cwd).resolve(strict=True)
    args = tuple(argv)

    async def execute(ctx, data):
        proc = await asyncio.create_subprocess_exec(
            *args, cwd=folder, stdin=-1, stdout=-1, stderr=-1, start_new_session=True
        )
        try:
            out, err = await asyncio.wait_for(
                proc.communicate(canonical(data).encode()), timeout
            )
        except BaseException:
            import os
            import signal

            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
            await proc.wait()
            raise
        record = {
            "exit": proc.returncode,
            "stdout": out[-65536:].decode(errors="replace"),
            "stderr": err[-65536:].decode(errors="replace"),
        }
        return Output(
            record,
            info={
                "tests": tests and proc.returncode == 0,
                "evidence": [digest(record)],
                "verified": tests and proc.returncode == 0,
            },
            success=proc.returncode == 0,
        )

    return Action(
        execute,
        repeatable=repeatable,
        version=digest([args, str(folder), tests, timeout]),
        description=args[0],
    )


def git_read(repo, revision, paths):
    """Pinned local Git evidence. Only registered paths are readable."""
    import subprocess

    from .policies import digest

    repo = Path(repo).resolve(strict=True)

    def read(*args):
        return subprocess.check_output(
            ["git", "-C", str(repo), *args], timeout=30
        ).decode()

    commit = read(
        "rev-parse", "--verify", "--end-of-options", revision + "^{commit}"
    ).strip()
    allowed = frozenset(paths)

    def execute(ctx, data):
        if not isinstance(data, dict) or data.get("path") not in allowed:
            raise Refused("Unregistered source")
        path = data["path"]
        text = read("show", commit + ":" + path)
        if "line" in data:
            idx = integer(data["line"], positive=True)
            text = text.splitlines()[idx - 1]
        evidence = [
            dict(commit=commit, path=path, line=data.get("line"), hash=digest(text))
        ]
        return Output(text, info=dict(evidence=evidence, verified=True))

    return Action(
        execute,
        repeatable=True,
        version=digest([commit, sorted(allowed)]),
        description="Read pinned Git files",
    )


def endpoint(url, *, headers=None, timeout=30, recover=None):
    """Register a fixed HTTPS application endpoint. Credentials stay in the adapter."""
    from .policies import digest

    parts = urlsplit(url)
    if (
        not parts.hostname
        or parts.username
        or parts.password
        or not (
            parts.scheme == "https"
            or parts.scheme == "http"
            and parts.hostname in ("localhost", "127.0.0.1", "::1")
        )
    ):
        raise ValueError("Expected HTTPS or loopback")

    class NoRedirect(HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            return None

    def execute(ctx, data):
        req = Request(
            url,
            data=canonical(data).encode(),
            headers={
                **(headers or {}),
                "Content-Type": "application/json",
                "Idempotency-Key": ctx.id,
            },
        )
        with build_opener(NoRedirect).open(req, timeout=timeout) as resp:
            content = resp.read(1048577)
            if len(content) > 1048576:
                raise ValueError("Reply too large")
            return json.loads(content)

    return Action(
        execute,
        recover=recover,
        version=digest([url, timeout]),
        description="Application endpoint",
    )
