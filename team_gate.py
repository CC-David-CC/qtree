#!/usr/bin/python3 -I
"""Standalone forced command. Install only via an existing trusted admin login."""

import json
import os
import re
import shlex
import subprocess
import sys
from pathlib import Path

BASE = Path.home() / ".config/qtree/ssh"
PROJECT = r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}"
REF = r"refs/heads/task/run-[0-9a-f]{20}/part-[0-9]+"


def git_request(command):
    args = shlex.split(command)
    if len(args) != 2 or args[0] not in ("git-upload-pack", "git-receive-pack"):
        raise ValueError
    m = re.fullmatch("/(" + PROJECT + r")\.git", args[1])
    if not m:
        raise ValueError
    path = Path.home() / "git/qtree" / (m[1] + ".git")
    if path.resolve() != path or not (path / "qtree-enabled").is_file():
        raise ValueError
    if args[0] == "git-receive-pack":
        hook = path / "hooks/pre-receive"
        if (
            hook.is_symlink()
            or not os.access(hook, os.X_OK)
            or hook.read_bytes() != Path(__file__).read_bytes()
        ):
            raise ValueError
        return [
            "/usr/bin/git",
            "-c",
            "core.hooksPath=" + str(path / "hooks"),
            "receive-pack",
            str(path),
        ]
    return ["/usr/bin/" + args[0], str(path)]


def pre_receive(stream):
    # Only creation of one new task ref, with one parent equal to main.
    (line,) = stream
    old, new, ref = line.split()
    if (
        old != "0" * 40
        or not re.fullmatch("[0-9a-f]{40}", new)
        or not re.fullmatch(REF, ref)
    ):
        raise ValueError

    def git(*args):
        return subprocess.check_output(["git", *args], text=True).strip()

    if git("cat-file", "-t", new) != "commit" or git(
        "show", "-s", "--format=%P", new
    ) != git("rev-parse", "refs/heads/main"):
        raise ValueError


def gate():
    if Path(sys.argv[0]).name == "pre-receive":
        return pre_receive(sys.stdin)
    config = json.loads((BASE / "peers.json").read_text())
    source = os.environ["SSH_CONNECTION"].split()[0]
    peer = config["senders"][source]
    command = os.environ.get("SSH_ORIGINAL_COMMAND", "")
    if command == "qtree-health-v1":
        print(config["host"])
        return
    env = {
        "HOME": str(Path.home()),
        "PATH": "/usr/bin:/bin",
        "LANG": "C.UTF-8",
        "USER": os.environ["USER"],
    }
    if config["git"]:
        argv = git_request(command)
    elif command == "qtree-v1":
        env["QTREE_PEER"] = peer
        argv = [str(Path.home() / ".local/bin/qtree"), "_gate"]
    else:
        raise ValueError
    os.execve(argv[0], argv, env)


if __name__ == "__main__":
    try:
        gate()
    except (OSError, ValueError, KeyError, IndexError, subprocess.SubprocessError):
        sys.exit("qtree access denied")
