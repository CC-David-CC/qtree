"""Open a two-file lesson in real Qtree Desk, or register it on an existing home."""

import argparse
import json
import os
import shutil
import signal
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
QTREE = ROOT / "qtree"
FILES = ("hello.py", "check_hello.py")


def prepare(repo):
    # Import only after selecting the lesson's private state directory.
    import team
    from qtree_code import sandbox, work
    from team_git import git, identity

    profile = json.loads((HERE / "profile.json").read_text())
    if "hello" in team.projects():
        path, current = work.policy("hello")
        if path != str(repo) or current != profile:
            raise ValueError(
                "A different hello project is registered. No changes made."
            )
        if git(repo, "status", "--porcelain"):
            raise ValueError(
                f"The lesson has local changes. Check {repo} before continuing."
            )
        return
    if repo.exists() or repo.is_symlink():
        raise ValueError(
            f"Keep the existing directory intact. Choose a fresh location for the lesson. Found {repo}"
        )
    if not shutil.which("git") or not shutil.which("bwrap"):
        raise ValueError("Install Git and bubblewrap on the project home first.")
    source = {name: (HERE / name).read_text() for name in FILES}
    if not sandbox.check(source, profile["checks"][0])["reproduced"]:
        raise ValueError(
            "Could not reproduce the spelling mistake in isolation. Check that bubblewrap can run."
        )
    repo.mkdir(mode=0o700, parents=True)
    git(repo, "init", "-q", "-b", "main")
    identity(repo, fixture=True)
    for name, text in source.items():
        (repo / name).write_text(text)
    (repo / ".gitignore").write_text("__pycache__/\n")
    git(repo, "add", "--", *FILES, ".gitignore")
    git(repo, "commit", "-q", "-m", "Start the hello exercise")
    subprocess.run(
        [QTREE, "project", "add", "hello", "--repo", repo, "--path", "hello.py"],
        check=True,
        stdout=subprocess.DEVNULL,
    )
    work.register("hello", profile)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--register",
        action="store_true",
        help="Use the existing project home and exit without opening Desk",
    )
    parser.add_argument(
        "--no-open",
        action="store_true",
        help="Print the private local Desk URL for manual opening",
    )
    args = parser.parse_args()
    os.umask(0o077)
    sys.path.insert(0, str(ROOT))
    base = Path.home() / "Projects/qtree-lessons"
    if not args.register:
        base /= "practice"
        os.environ["XDG_STATE_HOME"] = str(base / ".state")
        os.environ["QTREE_CONFIG"] = str(HERE / "practice.toml")
    repo = base / "hello"
    prepare(repo)
    if args.register:
        print(f"Project hello is registered at {repo}")
        return
    import team_desk

    def stop(*_):
        raise KeyboardInterrupt

    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGHUP, stop)
    if not args.no_open:
        if not shutil.which("chromium"):
            raise ValueError(
                "Run again with --no-open and open the private URL in your browser."
            )
        print(
            f"Opening hello in Desk. Leave this terminal open. Files are in {repo}",
            flush=True,
        )
    cmd = ["--project", "hello"]
    if args.no_open:
        cmd.append("--no-open")
    with subprocess.Popen(
        [QTREE, "service", "run"], stdin=subprocess.DEVNULL, start_new_session=True
    ) as service:
        try:
            team_desk.main(cmd)
        finally:
            if service.poll() is None:
                service.terminate()


if __name__ == "__main__":
    try:
        main()
    except KeyboardInterrupt:
        pass
    except ValueError as error:
        raise SystemExit(str(error)) from None
