"""Local Basic projects. The project is an empty checkout until someone saves files.

Keep the registry in qtree's private state. No executable profiles or commands
come from the checkout. Checks see the same saved bytes as Source, including
new files which have not been staged. Other project types stay independent.
"""

import fcntl
import hashlib
import json
import os
import re
import stat
import subprocess
import time
from pathlib import Path

import team_store as db

from . import index, sandbox, syntax

LIMIT = 1500
IGNORE = {"node_modules", "vendor", "target", "dist", "build", "__pycache__", "venv"}
MAX_BYTES = 32 << 20
TEST = re.compile(r"(?:test.*|check_.+|.+_test)\.py$")
NO_TESTS = "Save a Python unittest in test_*.py, *_test.py or check_*.py."
EMPTY = "Choose a new, empty folder. Existing projects stay unchanged."


def _git(root, *args, optional=False):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
    proc = subprocess.run(
        [
            "/usr/bin/git",
            "--no-optional-locks",
            "-c",
            "core.hooksPath=/dev/null",
            "-c",
            "core.fsmonitor=false",
            "-C",
            root,
            *args,
        ],
        stdin=subprocess.DEVNULL,
        check=False,
        capture_output=True,
        timeout=10,
        env=dict(
            env,
            GIT_TERMINAL_PROMPT="0",
            GIT_CONFIG_NOSYSTEM="1",
            GIT_CONFIG_GLOBAL=os.devnull,
        ),
    )
    if proc.returncode:
        if optional and proc.returncode == 1:
            return ""
        raise ValueError(
            "Cannot read the local Git repository. Check the folder and Git permissions."
        )
    return proc.stdout.decode("utf-8", "replace").rstrip("\n")


def _identity(root):
    parts = [root, root / ".git"]
    if root.resolve() != root:
        raise ValueError("The project folder has moved.")
    values = [p.lstat() for p in parts]
    if any(not stat.S_ISDIR(s.st_mode) or s.st_uid != os.getuid() for s in values):
        raise ValueError("The project folder or its Git directory changed.")
    return [[s.st_dev, s.st_ino] for s in values]


def folder(name):
    if not isinstance(name, str) or not (entry := db.get("basic", name)):
        raise ValueError("Choose a project created with New project or qtree init.")
    root = Path(entry["folder"])
    try:
        if entry["identity"] == _identity(root):
            return root
    except OSError:
        pass
    raise ValueError(
        "The original project folder is missing or was replaced. Restore it to "
        + str(root)
    )


def here():
    cwd = str(Path.cwd())
    return next(
        (k for k, v in db.all_items("basic").items() if v["folder"] == cwd), None
    )


def listing():
    return [
        {"name": name, "folder": row["folder"], "created": row["created"]}
        for name, row in sorted(
            db.all_items("basic").items(), key=lambda x: -x[1]["created"]
        )
    ]


def create(name, *, current=False, parent=""):
    """A name is reserved once across all local interfaces and project types."""
    if (
        not isinstance(name, str)
        or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", name)
        or name == "local"
    ):
        raise ValueError(
            "Use 1 to 64 letters, numbers, dashes or underscores. Start with a letter or number. The name local is reserved."
        )
    if (
        not isinstance(parent, str)
        or len(parent) > 256
        or any(
            not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]*", part)
            for part in (parent.split("/") if parent else [])
        )
    ):
        raise ValueError("Use a relative folder under Projects, for example lessons.")
    base = Path.home() / "Projects"
    root = Path.cwd() if current else base / parent / name
    if current and (root.name != name or parent):
        raise ValueError(EMPTY)
    if root.resolve() != root or root == Path.home() or not str(root).isprintable():
        raise ValueError(EMPTY)
    with db.database() as conn:
        conn.execute("BEGIN IMMEDIATE")
        if conn.execute(
            "SELECT 1 FROM registry WHERE name=? AND kind IN ('basic','project','link','frozen')",
            (name,),
        ).fetchone():
            raise ValueError(
                "That name is already registered. Open the project or choose another name."
            )
        if any((p / ".git").exists() for p in root.parents):
            raise ValueError("Choose a folder outside other Git repositories.")
        if current:
            if any(root.iterdir()) or root.stat().st_uid != os.getuid():
                raise ValueError(EMPTY)
        else:
            try:
                root.mkdir(mode=0o700, parents=True)
            except FileExistsError:
                raise ValueError(EMPTY) from None
        if root.resolve() != root or any(root.iterdir()):
            raise ValueError(EMPTY)
        _git(root, "init", "--quiet", "--template=", "--initial-branch=main")
        record = {
            "folder": str(root),
            "created": time.time(),
            "identity": _identity(root),
        }
        conn.execute(
            "INSERT INTO registry VALUES ('basic', ?, ?)", (name, json.dumps(record))
        )
    return {"name": name, "folder": str(root), "home": db.HOME}


def _read(root, path):
    # Open every component relative to its parent without following links.
    fd = os.open(root, os.O_DIRECTORY | os.O_NOFOLLOW)
    try:
        for part in Path(path).parts:
            child = os.open(
                part, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK, dir_fd=fd
            )
            os.close(fd)
            fd = child
        info = os.fstat(fd)
        if (
            not stat.S_ISREG(info.st_mode)
            or info.st_nlink != 1
            or info.st_uid != os.getuid()
        ):
            raise ValueError("Only regular project files are supported.")
        with os.fdopen(fd, "rb", closefd=False) as stream:
            return index.clean(stream.read((1 << 20) + 1).decode())
    finally:
        os.close(fd)


def snapshot(name):
    root = folder(name)
    head = _git(root, "rev-parse", "--verify", "--quiet", "HEAD", optional=True)
    branch = _git(root, "symbolic-ref", "--short", "-q", "HEAD", optional=True)
    previous = {}
    if head:
        for row in _git(root, "ls-tree", "-rz", head).split("\0"):
            if row:
                meta, path = row.split("\t", 1)
                previous[path] = meta.split()[-1]
    candidates = _git(
        root, "ls-files", "-z", "--cached", "--others", "--exclude-standard"
    )
    files, entries, omitted = {}, [], []
    total = 0
    for path in sorted((set(candidates.split("\0")) | set(previous)) - {""}):
        parts = Path(path).parts
        if any(p.startswith(".") or p in IGNORE for p in parts):
            continue
        if len(entries) + len(omitted) >= LIMIT:
            raise ValueError(
                "More than 1,500 files. Ignore dependencies and build outputs in Git."
            )
        if not sandbox.path_ok(path):
            omitted.append(path)
            continue
        old = previous.get(path)
        try:
            text = _read(root, path)
        except FileNotFoundError:
            if old:
                entries.append({"path": path, "change": "deleted", "test": False})
            continue
        except (ValueError, OSError):
            omitted.append(path)
            continue
        data = text.encode()
        total += len(data)
        if total > MAX_BYTES:
            raise ValueError(
                "Exceeds the 32 MiB text limit. Ignore build outputs in Git."
            )
        files[path] = text
        oid = hashlib.new(
            "sha256" if len(head) == 64 else "sha1",
            f"blob {len(data)}\0".encode() + data,
        ).hexdigest()
        change = "new" if not old else "modified" if old != oid else ""
        entries.append(
            {"path": path, "change": change, "test": bool(TEST.fullmatch(parts[-1]))}
        )
    if root != folder(name):
        raise ValueError("Project folder changed. Please refresh.")
    tests = [entry["path"] for entry in entries if entry["test"]]
    langs = sorted({syntax.language(p) for p in files} - {"document"})
    snapshot_id = db.digest([files, omitted])
    return {
        "name": name,
        "folder": str(root),
        "home": db.HOME,
        "branch": branch or "detached",
        "commit": head,
        "files": entries,
        "tests": tests,
        "languages": langs,
        "omitted": omitted,
        "snapshot": snapshot_id,
    }, files


def status(name):
    row, _ = snapshot(name)
    history = db.get("basic-history", name, [])
    return dict(
        row,
        history=history,
        stale=bool(history and history[0]["snapshot"] != row["snapshot"]),
    )


def source(name, path):
    if not sandbox.path_ok(path):
        raise ValueError("Choose a project file.")
    row, files = snapshot(name)
    if path not in files:
        raise ValueError("File is missing or unavailable. Refresh the project.")
    return {"path": path, "text": files[path], "snapshot": row["snapshot"]}


def _detail(text):
    # A test can write control sequences or sensitive values to stderr.
    text = "".join(c for c in text if c.isprintable() or c in "\n\t")
    try:
        return index.clean(text)[-5000:]
    except ValueError:
        return "Output hidden because it may include credentials."


def _validate(row, files):
    tests = row["tests"]
    if row["omitted"]:
        return {
            "state": "incomplete",
            "detail": "Some files cannot be included. Check excluded files and ignore unrelated files before running tests.\n"
            + "\n".join(ascii(path) for path in row["omitted"][:10]),
        }
    if not tests:
        return {"state": "no tests", "detail": NO_TESTS}
    try:
        code, out, err = sandbox.run(
            files,
            ["python3", "-I", "/controller/basic_runner.py", *tests],
            timeout=60,
            cap=1 << 20,
        )
    except (OSError, ValueError) as exc:
        return {"state": "error", "detail": f"Could not run isolated checks. {exc}"}
    # The runner returns a structured summary. A successful process exit
    # without evidence of executed tests must never be displayed as a pass.
    try:
        result = json.loads(out.splitlines()[-1])
        if code or any(
            type(result[key]) is not int or result[key] < 0
            for key in ("ran", "failed", "errors", "skipped")
        ):
            raise ValueError
    except (ValueError, TypeError, KeyError, IndexError):
        return {
            "state": "error",
            "detail": "Test runner stopped without a valid report.\n"
            + _detail(err)[-2000:],
        }
    passed = result["ran"] - result["failed"] - result["errors"] - result["skipped"]
    state = (
        "error"
        if result["errors"] or passed < 0
        else "failed"
        if result["failed"]
        else "no tests"
        if not result["ran"]
        else "incomplete"
        if result["skipped"]
        else "passed"
    )
    detail = _detail(err)
    if not result["ran"]:
        detail += (
            "\nNo unittest cases ran. Use unittest.TestCase with methods named test_*."
        )
    return dict(
        state=state,
        passed=max(0, passed),
        detail=detail,
        **{k: result[k] for k in ("ran", "failed", "errors", "skipped")},
    )


def check(name):
    folder(name)
    with (db.ROOT / f"basic-{name}.lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise ValueError(
                "Tests are already running. Refresh in a moment."
            ) from None
        row, files = snapshot(name)
        start = time.monotonic()
        result = dict(
            _validate(row, files),
            snapshot=row["snapshot"],
            when=time.time(),
            seconds=round(time.monotonic() - start, 3),
            tests=row["tests"],
        )
        history = db.get("basic-history", name, [])
        db.put("basic-history", name, [result, *history[:9]])
        return status(name)
