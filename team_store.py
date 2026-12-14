"""Private project registry and durable run journal. Only the home writes work."""

import hashlib
import json
import os
import sqlite3
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

from team_access import local_name

HOME = local_name()
ROOT = Path(os.getenv("XDG_STATE_HOME", Path.home() / ".local/state")) / "qtree"
ACTIVE = ("queued", "running", "settling")


def digest(data):
    return hashlib.sha256(
        json.dumps(data, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


@contextmanager
def database():
    ROOT.mkdir(parents=True, exist_ok=True, mode=0o700)
    if (
        ROOT.is_symlink()
        or ROOT.stat().st_uid != os.getuid()
        or ROOT.stat().st_mode & 0o077
    ):
        raise ValueError("Make the qtree state directory private first")
    con = sqlite3.connect(ROOT / "teams.sqlite", timeout=15)
    con.row_factory = sqlite3.Row
    try:
        con.executescript("""
          CREATE TABLE IF NOT EXISTS registry (kind, name, data, PRIMARY KEY(kind,name));
          CREATE TABLE IF NOT EXISTS runs (id TEXT PRIMARY KEY, created REAL, state TEXT,
              spec TEXT, proof TEXT, work TEXT, stop INTEGER DEFAULT 0);
          CREATE TABLE IF NOT EXISTS archives (id TEXT PRIMARY KEY,project TEXT,data TEXT);
          CREATE TABLE IF NOT EXISTS tasks (
              run TEXT, part TEXT, project TEXT, created REAL, body TEXT, state TEXT,
              writer TEXT, lease TEXT, until REAL, receipt TEXT, sha TEXT, error TEXT,
              PRIMARY KEY(run,part));
          CREATE INDEX IF NOT EXISTS tasks_poll ON tasks(project,state);
          CREATE TABLE IF NOT EXISTS observations (run, step, target, role, verdict,
              seconds REAL, cost INTEGER, PRIMARY KEY(run,step));
        """)
        with con:
            yield con
    finally:
        con.close()


def put(kind, name, value):
    with database() as db:
        if kind in ("project", "link"):
            db.execute("BEGIN IMMEDIATE")
            if db.execute(
                "SELECT 1 FROM registry WHERE kind='basic' AND name=?", (name,)
            ).fetchone():
                raise ValueError("A Basic project already uses this name")
        db.execute(
            "INSERT OR REPLACE INTO registry VALUES(?,?,?)",
            (kind, name, json.dumps(value)),
        )


def all_items(kind):
    with database() as db:
        return {
            r["name"]: json.loads(r["data"])
            for r in db.execute(
                "SELECT * FROM registry WHERE kind=? ORDER BY name", (kind,)
            )
        }


def get(kind, name, default=None):
    return all_items(kind).get(name, default)


def create(spec, identity=None):
    rid = identity or "run-" + uuid.uuid4().hex[:20]
    with database() as db:
        db.execute(
            "INSERT INTO runs(id,created,state,spec,proof,work) VALUES(?,?,'preview',?,?,?)",
            (rid, time.time(), json.dumps(spec), digest(spec), '{"steps":{}}'),
        )
    return read(rid)


def read(rid):
    with database() as db:
        r = db.execute("SELECT * FROM runs WHERE id=?", (rid,)).fetchone()
        if not r:
            saved = db.execute(
                "SELECT data FROM archives WHERE id=?", (rid,)
            ).fetchone()
            if saved:
                archived = json.loads(saved[0])
                if digest(archived["spec"]) != archived["proof"]:
                    raise ValueError("Archived scope changed")
                return dict(archived, archived=True)
            raise ValueError("Unknown team run on " + HOME)
        receipts = db.execute(
            "SELECT part,receipt FROM tasks WHERE run=? AND receipt IS NOT NULL", (rid,)
        ).fetchall()
    data = dict(r)
    for key in ("spec", "work"):
        data[key] = json.loads(data[key])
    if digest(data["spec"]) != data["proof"] or data["spec"]["home"] != HOME:
        raise ValueError("Run policy or home has changed")
    for receipt in receipts:
        data["work"]["steps"]["writer-" + receipt["part"]] = dict(
            json.loads(receipt["receipt"]), role="edit", kind="writer"
        )
    data["cc"] = sum(j.get("cc", 0) for j in data["work"]["steps"].values())
    return data


def listing(active=False, thread=None, project=None):
    with database() as db:
        rows = db.execute(
            "SELECT id, state, created, spec FROM runs ORDER BY created "
            + ("ASC" if active else "DESC")
        ).fetchall()
    result = []
    for r in rows:
        spec = json.loads(r["spec"])
        if active and r["state"] not in ACTIVE:
            continue
        if thread and thread != spec.get("origin_thread"):
            continue
        if project and spec.get("project") != project:
            continue
        result.append(
            {
                "id": r["id"],
                "state": r["state"],
                "created": r["created"],
                "home": HOME,
                "project": spec.get("project"),
                "lead": spec["lead"],
            }
        )
    if active:
        return result
    if not thread:
        with database() as con:
            for item in con.execute("SELECT data FROM archives"):
                r = json.loads(item[0])
                if project and r["spec"]["project"] != project:
                    continue
                result.append(
                    {
                        "id": r["id"],
                        "state": r["state"],
                        "created": r["created"],
                        "home": HOME,
                        "project": r["spec"]["project"],
                        "lead": r["spec"]["lead"],
                        "archived": True,
                    }
                )
    return sorted(result, key=lambda r: -r["created"])[:50]


def approve(rid, proof):
    row = read(rid)
    if row.get("archived") or row["proof"] != proof:
        raise ValueError("Review the exact scope before approval")
    with database() as db:
        db.execute("BEGIN IMMEDIATE")
        if db.execute(
            "SELECT 1 FROM registry WHERE kind='frozen' AND name=? AND data='true'",
            (row["spec"].get("project"),),
        ).fetchone():
            raise ValueError("Project frozen for relocation")
        db.execute(
            "UPDATE runs SET state='queued' WHERE id=? AND proof=? AND state='preview' AND stop=0",
            (rid, proof),
        )
    return read(rid)


def cancel(rid):
    with database() as db:
        db.execute(
            """UPDATE runs SET stop=1, state=CASE WHEN state IN ('preview','queued')
                   THEN 'cancelled' ELSE state END WHERE id=? AND state IN
                   ('preview','queued','running','settling')""",
            (rid,),
        )
    return read(rid)


def save(rid, work, state="running"):
    with database() as db:
        changed = db.execute(
            """UPDATE runs SET work=?, state=? WHERE id=?
                AND state IN ('queued','running','settling')""",
            (json.dumps(work), state, rid),
        )
        if not changed.rowcount:
            raise RuntimeError("Run is no longer active")


def observe(rid, key, job, verdict):
    if verdict not in ("pass", "fail", "useful", "incorrect"):
        raise ValueError("Unknown outcome")
    with database() as db:
        db.execute(
            "INSERT OR REPLACE INTO observations VALUES(?,?,?,?,?,?,?)",
            (
                rid,
                key,
                job["target"],
                job["role"],
                verdict,
                job.get("seconds"),
                job.get("cc"),
            ),
        )


def scores():
    with database() as db:
        return [
            dict(r)
            for r in db.execute("""SELECT target,role, count(*) AS samples,
               sum(verdict IN ('pass','useful')) AS good, avg(seconds) AS seconds,
               avg(cost) AS cc FROM observations GROUP BY target,role ORDER BY target,role""")
        ]
