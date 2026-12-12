"""Content-addressed syntax, revision-specific relationships and scoped FTS."""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import sqlite3
from collections import defaultdict
from pathlib import Path

import team_store as db
from qtree_flow.policies import canonical, digest
from qtree_harness.registry import keys
from team_engine import safe_text
from team_git import git

from . import sandbox, syntax

VERSION = "map-1"
SERVICES = {
    "python": "Pyright",
    "rust": "rust-analyzer",
    "clang": "Clang",
    "typescript": "TypeScript",
}
KINDS = (
    "files",
    "symbols",
    "calls",
    "callers",
    "callees",
    "references",
    "imports",
    "type",
    "tests",
    "coverage",
    "history",
    "changes",
    "source",
    "search",
    "graph",
    "issues",
)


def clean(data):
    if not isinstance(data, str) or "\0" in data or len(data.encode()) > 1 << 20:
        raise ValueError("Use scoped text files under 1 MiB")
    for i in range(0, len(data), 15000):
        chunk = data[i : i + 16000]
        if chunk.strip():
            safe_text(chunk)
    return data


def sources(repo, rev, paths, *, test_only=False):
    if not re.fullmatch(r"[0-9a-f]{40}(?:[0-9a-f]{24})?", rev):
        raise ValueError("Pin a full commit")
    if (
        not paths
        or len(paths) > 1500
        or len(paths) != len(set(paths))
        or not all(sandbox.path_ok(p) for p in paths)
    ):
        raise ValueError("Use explicit approved relative paths")
    rows = (
        git(repo, "ls-tree", "-rlz", rev, "--", *paths, binary=True)
        .decode()
        .split("\0")
    )
    result = {}
    total = 0
    for row in rows:
        if not row:
            continue
        meta, path = row.split("\t", 1)
        mode, kind, oid, size = meta.split()
        if (
            mode not in ("100644", "100755")
            or kind != "blob"
            or path not in paths
            or int(size) > 1 << 20
        ):
            raise ValueError("Unapproved or non-regular source")
        total += int(size)
        if total > 32 << 20:
            raise ValueError("Narrow the approved set to 32 MiB")
        data = git(repo, "cat-file", "blob", oid, binary=True).decode()
        result[path] = data if test_only else clean(data)
    if not result:
        raise ValueError("No approved files in this revision")
    return result


def build_edges(files, parsed, semantic):
    by_name = defaultdict(list)
    modules = defaultdict(list)
    for path, doc in parsed.items():
        modules[Path(path).stem].append(path)
        for s in doc["symbols"]:
            if s["kind"] != "import":
                by_name[s["name"]].append((path, s["line"]))
    for path, doc in parsed.items():
        for ref in doc["refs"]:
            line = ref["line"]
            name = ref["name"]
            target = semantic.get((path, line, name, ref["column"]))
            choices = (
                by_name[name]
                if ref["kind"] != "imports"
                else [(p, 1) for p in modules[Path(name.split("::")[0]).stem]]
            )
            if target:
                dest, at, typ, source = target
                proof = "confirmed"
            else:
                dest, at = choices[0] if len(choices) == 1 else (None, None)
                typ = ""
                source = "syntax"
                proof = "inferred" if dest else "unresolved"
            owners = [
                s
                for s in doc["symbols"]
                if s["line"] <= line <= s["end"] and s["kind"] != "import"
            ]
            owner = min(owners, key=lambda s: s["end"] - s["line"], default={})
            yield dict(
                path=path,
                **ref,
                owner=owner.get("name", ""),
                target=dest,
                at=at,
                type=typ,
                source=source,
                proof=proof,
            )


def analyze(files, parsed):
    facts = {}
    issues = []
    groups = defaultdict(list)
    for p, item in parsed.items():
        l = item["language"]
        if l == "document":
            continue
        key = (
            l
            if l in ("python", "rust")
            else "clang"
            if l in ("c", "cpp")
            else "typescript"
        )
        groups[key].append(p)
    for key, paths in groups.items():
        try:
            status, out, _ = sandbox.run(
                files,
                ["python3", "-I", "/controller/analyze.py", key, *paths],
                timeout=40,
            )
            if status:
                raise ValueError
            rows, partial = json.loads(out)
            for p, line, name, dest, at, typ, col in rows:
                if p in files and dest in files:
                    facts[p, line, name, col] = (dest, at, typ, SERVICES[key])
            if partial:
                issues.append(SERVICES[key] + " reached its lookup bound")
        except (ValueError, OSError, TypeError, KeyError):
            issues.append(
                SERVICES[key]
                + " unavailable or incomplete. Remaining links are unconfirmed."
            )
    return facts, issues


def parse(files):
    parsed = {}
    foreign = []
    for p, text in files.items():
        if syntax.language(p) not in ("document", "python"):
            foreign.append(p)
            continue
        try:
            parsed[p] = syntax.parse(p, text)
        except (SyntaxError, ValueError, RecursionError):
            parsed[p] = dict(
                language=syntax.language(p),
                symbols=[],
                refs=[],
                issues=["Parse failed"],
            )
    if foreign:
        status, out, _ = sandbox.run(
            {p: files[p] for p in foreign},
            ["python3", "-I", "/controller/analyze.py", "parse", *foreign],
        )
        if status:
            raise ValueError(
                "Install qtree language tools on the home or narrow the source set"
            )
        parsed.update(json.loads(out))
    return parsed


def measure(files, commands):
    reports = []
    for argv in commands:
        if not argv or argv[0] not in ("python", "c", "cpp", "rust", "v8"):
            raise ValueError("Unsupported coverage adapter")
        code, out, _ = sandbox.run(
            files, ["python3", "-I", "/controller/measure.py", *argv]
        )
        lines = {} if code else json.loads(out)
        hits = {
            p: sorted(set(v))
            for p, v in lines.items()
            if p in files
            and isinstance(v, list)
            and all(type(n) is int and 0 < n <= len(files[p].splitlines()) for n in v)
        }
        reports.append(
            dict(command=argv, proof="observed" if hits else "unresolved", hits=hits)
        )
    return reports


@contextlib.contextmanager
def database(project):
    folder = db.ROOT / "maps"
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    if (
        folder.is_symlink()
        or folder.stat().st_uid != os.getuid()
        or folder.stat().st_mode & 0o077
    ):
        raise ValueError("Make map directory private")
    with contextlib.closing(
        sqlite3.connect(folder / (digest(project) + ".sqlite"), timeout=60)
    ) as con:
        con.executescript("""
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS syntax(hash TEXT PRIMARY KEY,body TEXT);
        CREATE TABLE IF NOT EXISTS maps(id TEXT PRIMARY KEY, body TEXT,checksum TEXT);
        CREATE VIRTUAL TABLE IF NOT EXISTS lines USING fts5(id UNINDEXED,path UNINDEXED,line UNINDEXED,content);
        """)
        with con:
            yield con


def read(project, token):
    with database(project) as con:
        item = con.execute(
            "SELECT body,checksum FROM maps WHERE id=?", (token,)
        ).fetchone()
        if not item or digest(json.loads(item[0])) != item[1]:
            raise ValueError("Missing or damaged map. Rebuild from the pinned revision")
        return json.loads(item[0])


def build(
    project,
    repo,
    rev,
    paths,
    *,
    compare=None,
    history=True,
    external=None,
    coverage=None,
    semantic=True,
    refresh=False,
):
    files = sources(repo, rev, paths)
    for p, text in (external or {}).items():
        if not sandbox.path_ok(p) or not p.startswith("external/") or p in files:
            raise ValueError("Invalid registered external source")
        files[p] = clean(text)
    hashes = {p: hashlib.sha256(s.encode()).hexdigest() for p, s in files.items()}
    ident = digest(
        [VERSION, rev, sorted(paths), hashes, compare, history, coverage, semantic]
    )
    cache = {p: digest([VERSION, p, h]) for p, h in hashes.items()}
    with database(project) as con:
        if (
            not refresh
            and con.execute("SELECT 1 FROM maps WHERE id=?", (ident,)).fetchone()
        ):
            return read(project, ident)
        parsed = {
            p: json.loads(item[0])
            for p, h in cache.items()
            if (
                item := con.execute(
                    "SELECT body FROM syntax WHERE hash=?", (h,)
                ).fetchone()
            )
        }
    reused = len(parsed)
    new = parse({p: text for p, text in files.items() if p not in parsed})
    parsed.update(new)
    facts, issues = (
        analyze(files, parsed) if semantic else ({}, ["Semantic analysis disabled"])
    )
    logs = []
    if history:
        for line in git(
            repo, "log", "--max-count=40", "--format=%H %s", rev, "--", *paths
        ).splitlines():
            sha, _, subject = line.partition(" ")
            try:
                clean(subject)
            except ValueError:
                subject = "[withheld]"
            logs.append(dict(commit=sha, subject=subject[:240]))
    changes = []
    if compare:
        before = sources(repo, compare, paths)
        import difflib

        for p in sorted(set(before) | set(files) - set(external or {})):
            if before.get(p) != files.get(p):
                diff = "".join(
                    difflib.unified_diff(
                        before.get(p, "").splitlines(True),
                        files.get(p, "").splitlines(True),
                        p,
                        p,
                        n=3,
                    )
                )
                changes.append(
                    dict(
                        path=p,
                        diff=diff[:12000],
                        truncated=len(diff) > 12000,
                        status="added"
                        if p not in before
                        else "deleted"
                        if p not in files
                        else "modified",
                    )
                )
    meta = []
    symbols = []
    for p in sorted(files):
        doc = parsed[p]
        meta.append(
            dict(
                path=p,
                language=doc["language"],
                sha256=hashes[p],
                lines=len(files[p].splitlines()),
                external=p in (external or {}),
            )
        )
        symbols.extend(dict(path=p, **s) for s in doc["symbols"])
        issues.extend(p + " · " + msg for msg in doc["issues"])
    result = dict(
        id=ident,
        revision=rev,
        compare=compare,
        files=meta,
        symbols=symbols,
        edges=list(build_edges(files, parsed, facts)),
        history=logs,
        changes=changes,
        issues=issues,
        coverage=coverage or [],
        reused=reused,
    )
    with database(project) as con:
        con.executemany(
            "INSERT OR REPLACE INTO syntax VALUES(?,?)",
            [(cache[p], canonical(v)) for p, v in new.items()],
        )
        con.execute("DELETE FROM lines WHERE id=?", (ident,))
        con.executemany(
            "INSERT INTO lines VALUES(?,?,?,?)",
            (
                (ident, p, i, line)
                for p, text in files.items()
                for i, line in enumerate(text.splitlines(), 1)
            ),
        )
        con.execute(
            "INSERT OR REPLACE INTO maps VALUES(?,?,?)",
            (ident, canonical(result), digest(result)),
        )
    return result


def query(project, m, request):
    keys(request, ["kind"], ["term", "path", "line", "limit", "offset", "proof"])
    kind = request["kind"]
    term = request.get("term", "")
    path = request.get("path")
    n = request.get("limit", 30)
    line = request.get("line", 1)
    offset = request.get("offset", 0)
    if (
        kind not in KINDS
        or not isinstance(term, str)
        or len(term) > 140
        or type(n) != int
        or not 1 <= n <= 100
        or type(offset) != int
        or not 0 <= offset <= 100000
        or type(line) != int
        or line < 1
        or path is not None
        and path not in {f["path"] for f in m["files"] + m["changes"]}
    ):
        raise ValueError("Invalid scoped map query")
    if kind in ("source", "search"):
        with database(project) as con:
            if kind == "source":
                if not path:
                    raise ValueError("Choose a file")
                rows = con.execute(
                    "SELECT path,line,content FROM lines WHERE id=? AND path=? AND line>=? ORDER BY line LIMIT ? OFFSET ?",
                    (m["id"], path, line, n, offset),
                ).fetchall()
            else:
                terms = re.findall(r"\w+", term)[:8]
                if not terms:
                    raise ValueError("Supply a search term")
                rows = con.execute(
                    "SELECT path,line,content FROM lines WHERE lines MATCH ? AND id=? AND (? IS NULL OR path=?) ORDER BY rank LIMIT ? OFFSET ?",
                    (
                        " OR ".join('"' + s + '"' for s in terms),
                        m["id"],
                        path,
                        path,
                        n,
                        offset,
                    ),
                ).fetchall()
        data = [dict(path=p, line=i, text=s[:1600]) for p, i, s in rows]
    else:
        if kind in ("files", "symbols", "coverage", "history", "changes", "issues"):
            data = m[kind]
        elif kind == "tests":
            data = [s for s in m["symbols"] if s["test"]]
        else:
            data = [
                e
                for e in m["edges"]
                if (
                    kind == "graph"
                    or e["kind"]
                    == ("calls" if kind in ("callers", "callees") else kind)
                )
                and (not request.get("proof") or request["proof"] == e["proof"])
            ]
            if kind in ("callers", "callees") and term:
                data = [
                    e
                    for e in data
                    if term == e["name" if kind == "callers" else "owner"]
                ]
        data = [
            x
            for x in data
            if (
                not path
                or isinstance(x, dict)
                and path in (x.get("path"), x.get("target"))
            )
            and term.casefold() in canonical(x).casefold()
        ][offset : offset + n]
    return dict(revision=m["revision"], compare=m["compare"], kind=kind, items=data)
