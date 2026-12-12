"""Single-home transactional workflow journal. A dispatch intent precedes every effect."""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
import sqlite3
import time
import uuid
from contextlib import contextmanager
from pathlib import Path

from .policies import canonical, digest, integer
from .spec import RUN, name

TERMINAL = {"completed", "failed", "cancelled"}
SCHEMA = """
CREATE TABLE IF NOT EXISTS runs(
 rid TEXT PRIMARY KEY, created REAL, started REAL, updated REAL,
 definition TEXT, spec TEXT, inputs TEXT, scope TEXT, proof TEXT, state TEXT,
 requested TEXT, project TEXT, priority INTEGER, concurrency INTEGER, budget INTEGER,
 reserved INTEGER DEFAULT 0, charged INTEGER DEFAULT 0, result TEXT, reason TEXT,
 owner TEXT, heartbeat REAL, parent TEXT, frozen INTEGER DEFAULT 0, node_count INTEGER DEFAULT 0);
CREATE INDEX IF NOT EXISTS runstate ON runs(state,priority,created);
CREATE TABLE IF NOT EXISTS nodes(
 rid TEXT, path TEXT, parent TEXT, op TEXT, state TEXT, start REAL, finish REAL,
 input_hash TEXT, output_hash TEXT, record TEXT, result TEXT,
 reserved INTEGER DEFAULT 0, charged INTEGER DEFAULT 0,
 PRIMARY KEY(rid,path));
CREATE TABLE IF NOT EXISTS attempts(
 id TEXT PRIMARY KEY, rid TEXT, path TEXT, ordinal INTEGER, worker TEXT, action TEXT,
 state TEXT,start REAL, finish REAL, deadline REAL, lease REAL, owner TEXT,
 input_hash TEXT, ceiling INTEGER, scopes TEXT, resources TEXT, validation TEXT, checkpoint TEXT,
 result TEXT, cost INTEGER, reason TEXT, UNIQUE(rid,path,ordinal));
CREATE INDEX IF NOT EXISTS dispatch ON attempts(state,worker);
CREATE TABLE IF NOT EXISTS artifacts(hash TEXT PRIMARY KEY, body TEXT);
CREATE TABLE IF NOT EXISTS receipts(id TEXT PRIMARY KEY, attempt TEXT UNIQUE, digest TEXT, body TEXT, cost INTEGER);
CREATE TABLE IF NOT EXISTS tails(rid TEXT,path TEXT,recipe TEXT,PRIMARY KEY(rid,path));
CREATE TABLE IF NOT EXISTS signals(rid TEXT,key TEXT,body TEXT,created REAL,PRIMARY KEY(rid,key));
CREATE TABLE IF NOT EXISTS snapshots(rid TEXT,key TEXT,hash TEXT,path TEXT,created REAL,PRIMARY KEY(rid,key));
CREATE TABLE IF NOT EXISTS decisions(rid TEXT,path TEXT,kind TEXT,body TEXT,seq INTEGER,
 PRIMARY KEY(rid,path,kind));
CREATE TABLE IF NOT EXISTS events(seq INTEGER PRIMARY KEY, rid TEXT, path TEXT, at REAL, event TEXT, data TEXT);
CREATE INDEX IF NOT EXISTS trace ON events(rid,seq);
CREATE TABLE IF NOT EXISTS capacities(worker TEXT PRIMARY KEY,slots INTEGER,updated REAL);
CREATE TABLE IF NOT EXISTS stats(worker TEXT,action TEXT,attempts INTEGER,successful INTEGER,
 accepted INTEGER,seconds REAL,cc INTEGER,PRIMARY KEY(worker,action));
PRAGMA user_version=1;
"""


SCHEDULING = """
CREATE TABLE IF NOT EXISTS contenders(
    worker TEXT, rid TEXT, project TEXT, priority INTEGER, entered REAL, touched REAL,
    PRIMARY KEY(worker,rid));
CREATE TABLE IF NOT EXISTS turns(
    worker TEXT, kind TEXT, id TEXT, last REAL, PRIMARY KEY(worker,kind,id));
CREATE INDEX IF NOT EXISTS executing ON attempts(rid,state);
CREATE INDEX IF NOT EXISTS children ON nodes(rid,parent);
PRAGMA user_version=2;
"""


class Busy(RuntimeError):
    pass


class Corrupt(RuntimeError):
    pass


class Journal:
    def __init__(self, directory=None):
        self.root = Path(
            directory
            or Path(os.getenv("XDG_STATE_HOME", Path.home() / ".local/state"))
            / "qtree"
            / "workflows"
        )
        self.root.mkdir(mode=0o700, exist_ok=True, parents=True)
        st = self.root.lstat()
        if self.root.is_symlink() or st.st_uid != os.getuid() or st.st_mode & 0o077:
            raise ValueError("Use a private workflow directory")
        file = self.root / "workflows.sqlite"
        if file.is_symlink():
            raise ValueError("Invalid journal")
        self.db = sqlite3.connect(file, timeout=15, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.execute("PRAGMA journal_mode=WAL")
        self.db.execute("PRAGMA synchronous=FULL")
        version = self.db.execute("PRAGMA user_version").fetchone()[0]
        if not version:
            self.db.executescript(SCHEMA)
        elif version not in (1, 2):
            raise ValueError("Unsupported workflow database version")
        if version < 2:
            self.db.executescript(SCHEDULING)

    def close(self):
        self.db.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    @contextmanager
    def tx(self):
        self.db.execute("BEGIN IMMEDIATE")
        try:
            yield
            self.db.commit()
        except BaseException:
            self.db.rollback()
            raise

    @contextmanager
    def claim(self, rid):
        if not RUN.fullmatch(rid):
            raise ValueError("Invalid run ID")
        with (self.root / (rid + ".lock")).open("a") as file:
            try:
                fcntl.flock(file, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError:
                raise Busy("Run has an active coordinator") from None
            owner = uuid.uuid4().hex
            with self.tx():
                row = self.run(rid)
                if (
                    row["state"] not in ("queued", "running", "settling")
                    or row["frozen"]
                ):
                    raise Busy("Run is not runnable")
                now = time.time()
                self.db.execute(
                    """UPDATE runs SET owner=?,state='running',started=coalesce(started,?),
                       heartbeat=?,updated=? WHERE rid=?""",
                    (owner, now, now, now, rid),
                )
                self.event(
                    rid, "root", "claim", owner=owner, recovery=bool(row["owner"])
                )
            yield owner

    def heartbeat(self, rid, owner):
        now = time.time()
        with self.tx():
            if (
                self.db.execute(
                    "UPDATE runs SET heartbeat=? WHERE rid=? AND owner=?",
                    (now, rid, owner),
                ).rowcount
                != 1
            ):
                raise Busy("Stale coordinator")
            self.db.execute(
                "UPDATE attempts SET lease=? WHERE rid=? AND state='active' AND owner=?",
                (now + 30, rid, owner),
            )

    def event(self, rid, path, event, **data):
        return self.db.execute(
            "INSERT INTO events(rid,path,at,event,data) VALUES(?,?,?,?,?)",
            (rid, path, time.time(), event, canonical(data)),
        ).lastrowid

    def artifact(self, value):
        raw = canonical(value)
        key = hashlib.sha256(raw.encode()).hexdigest()
        self.db.execute("INSERT OR IGNORE INTO artifacts VALUES(?,?)", (key, raw))
        return key

    def read_artifact(self, key):
        row = self.db.execute(
            "SELECT body FROM artifacts WHERE hash=?", (key,)
        ).fetchone()
        if not row or hashlib.sha256(row[0].encode()).hexdigest() != key:
            raise Corrupt("Missing or altered artifact")
        return json.loads(row[0])

    def create(self, spec, inputs, scope, project=None, *, rid=None, parent=None):
        rid = rid or "wf-" + uuid.uuid4().hex[:24]
        if not RUN.fullmatch(rid):
            raise ValueError("Invalid run ID")
        if project and not __import__("re").fullmatch(
            r"[a-zA-Z0-9][a-zA-Z0-9_-]{0,63}", project
        ):
            raise ValueError("Invalid project")
        now = time.time()
        proof = digest([rid, spec, inputs, scope, project, parent])
        if len(canonical(inputs).encode()) > 8 * 1024 * 1024:
            raise ValueError("Inputs exceed 8 MiB")
        with self.tx():
            existing = self.db.execute(
                "SELECT proof FROM runs WHERE rid=?", (rid,)
            ).fetchone()
            if existing:
                if existing[0] != proof:
                    raise ValueError("Run identity already bound")
                return self.run(rid)
            self.db.execute(
                """INSERT INTO runs(rid,created,updated,definition,spec,inputs,scope,proof,state,
                 project,priority,concurrency,budget,parent) VALUES(?,?,?,?,?,?,?,?,'preview',?,?,?,?,?)""",
                (
                    rid,
                    now,
                    now,
                    digest(spec),
                    canonical(spec),
                    canonical(inputs),
                    canonical(scope),
                    proof,
                    project,
                    spec.get("priority", 0),
                    scope["limit"],
                    spec.get("budget_cc"),
                    parent,
                ),
            )
            self.event(rid, "root", "preview", proof=proof)
        return self.run(rid)

    def run(self, rid):
        row = self.db.execute("SELECT * FROM runs WHERE rid=?", (rid,)).fetchone()
        if not row:
            raise ValueError("Unknown workflow run")
        out = dict(row)
        for key in ("spec", "inputs", "scope", "result"):
            if out[key] is not None:
                out[key] = json.loads(out[key])
        if (
            digest(
                [
                    rid,
                    out["spec"],
                    out["inputs"],
                    out["scope"],
                    out["project"],
                    out["parent"],
                ]
            )
            != out["proof"]
        ):
            raise Corrupt("Approved scope changed")
        if (
            out["budget"] != out["spec"].get("budget_cc")
            or not 0 < out["concurrency"] <= out["scope"]["limit"]
        ):
            raise Corrupt("Unapproved spending or capacity change")
        out["remaining_cc"] = (
            None
            if out["budget"] is None
            else out["budget"] - out["reserved"] - out["charged"]
        )
        return out

    def control(self, rid, op, *, proof=None, value=None, key=None):
        with self.tx():
            r = self.run(rid)
            state = r["state"]
            if r["frozen"]:
                raise ValueError("This run is archived")
            if op == "approve":
                if r["proof"] != proof:
                    raise ValueError("Preview changed")
                if state != "preview":
                    return r
                state = "queued"
            elif state in TERMINAL:
                if op == "cancel":
                    return r
                raise ValueError("Run already finished")
            elif op == "cancel":
                if state == "preview":
                    state = "cancelled"
                else:
                    self.db.execute(
                        "UPDATE runs SET requested='cancel' WHERE rid=?", (rid,)
                    )
                    if state == "paused":
                        state = "queued"
            elif state == "preview":
                raise ValueError("Approve the preview first")
            elif op == "pause":
                if r["requested"] == "cancel":
                    raise ValueError("Cancellation pending")
                self.db.execute("UPDATE runs SET requested='pause' WHERE rid=?", (rid,))
                if state == "queued":
                    state = "paused"
            elif op == "resume":
                if state not in ("paused", "settling"):
                    raise ValueError("Run is not paused")
                state = "queued"
                self.db.execute(
                    "UPDATE runs SET requested=NULL WHERE rid=? AND requested='pause'",
                    (rid,),
                )
            elif op == "limit":
                if integer(value, positive=True) > r["scope"]["limit"]:
                    raise ValueError("Concurrency exceeds approval")
                self.db.execute(
                    "UPDATE runs SET concurrency=? WHERE rid=?", (value, rid)
                )
            elif op == "signal":
                name(key)
                body = canonical(value)
                prior = self.db.execute(
                    "SELECT body FROM signals WHERE rid=? AND key=?", (rid, key)
                ).fetchone()
                if prior and prior[0] != body:
                    raise ValueError("Signal already set")
                self.db.execute(
                    "INSERT OR IGNORE INTO signals VALUES(?,?,?,?)",
                    (rid, key, body, time.time()),
                )
                if state == "paused" and r["reason"] == "signal:" + key:
                    state = "queued"
            else:
                raise ValueError("Unknown run control")
            self.db.execute(
                "UPDATE runs SET state=?,updated=? WHERE rid=?",
                (state, time.time(), rid),
            )
            self.event(rid, "root", op, key=key, value=value)
        return self.run(rid)

    def capacity(self, worker, slots):
        integer(slots)
        self.db.execute(
            "INSERT OR REPLACE INTO capacities VALUES(?,?,?)",
            (worker, slots, time.time()),
        )

    def state(self, rid, owner, state, *, result=None, reason=None):
        with self.tx():
            r = self.run(rid)
            if r["owner"] != owner:
                raise Busy("Stale coordinator")
            if r["requested"] == "cancel" and not self.unsettled(rid):
                state = "cancelled"
            if r["requested"] == "pause" and state == "completed":
                state, reason = "paused", "pause"
            if state in TERMINAL and (r["reserved"] or self.unsettled(rid)):
                raise Corrupt("Unsettled effects prevent completion")
            if state in TERMINAL:
                self.db.execute(
                    "UPDATE nodes SET state=?,finish=? WHERE rid=? AND state='running'",
                    (
                        "cancelled" if state == "cancelled" else "skipped",
                        time.time(),
                        rid,
                    ),
                )
                self.db.execute("DELETE FROM tails WHERE rid=?", (rid,))
            if (
                state == "paused"
                and reason
                and reason.startswith("signal:")
                and self.signal(rid, reason[7:]) is not None
            ):
                state = "queued"
            self.db.execute("DELETE FROM contenders WHERE rid=?", (rid,))
            self.db.execute(
                "UPDATE runs SET state=?,owner=NULL,updated=?,result=?,reason=? WHERE rid=?",
                (state, time.time(), canonical(result), reason, rid),
            )
            self.event(rid, "root", state, reason=reason)

    def signal(self, rid, key):
        return self.db.execute(
            "SELECT body FROM signals WHERE rid=? AND key=?", (rid, key)
        ).fetchone()

    def snapshot(self, rid, path, key, value):
        with self.tx():
            sha = self.artifact(value)
            self.db.execute(
                "INSERT OR IGNORE INTO snapshots VALUES(?,?,?,?,?)",
                (rid, key, sha, path, time.time()),
            )
            saved = self.db.execute(
                "SELECT hash,path FROM snapshots WHERE rid=? AND key=?", (rid, key)
            ).fetchone()
            if tuple(saved) != (sha, path):
                raise ValueError("Snapshot is immutable")
            self.event(rid, path, "snapshot", key=key, hash=sha)
        return value

    def restore(self, rid, key):
        row = self.db.execute(
            "SELECT hash FROM snapshots WHERE rid=? AND key=?", (rid, key)
        ).fetchone()
        if not row:
            raise ValueError("Missing snapshot " + key)
        return self.read_artifact(row[0])

    def node(self, rid, path):
        return self.db.execute(
            "SELECT * FROM nodes WHERE rid=? AND path=?", (rid, path)
        ).fetchone()

    def enter(self, rid, path, op, inputs, limit):
        row = self.node(rid, path)
        if row:
            if row["input_hash"] != digest(inputs) or row["op"] != op:
                raise Corrupt("Task input changed on recovery")
            return row
        with self.tx():
            if (
                self.db.execute(
                    "UPDATE runs SET node_count=node_count+1 WHERE rid=? AND node_count<?",
                    (rid, limit),
                ).rowcount
                != 1
            ):
                raise ValueError("Logical task limit reached")
            key = self.artifact(inputs)
            self.db.execute(
                """INSERT INTO nodes(rid,path,parent,op,state,start,input_hash)
                  VALUES(?,?,?,?,'running',?,?)""",
                (rid, path, path.rpartition("/")[0], op, time.time(), key),
            )
            self.event(rid, path, "enter", op=op, input=key)
        return self.node(rid, path)

    def decision(self, rid, path, kind, data=None):
        row = self.db.execute(
            "SELECT body FROM decisions WHERE rid=? AND path=? AND kind=?",
            (rid, path, kind),
        ).fetchone()
        if row:
            return json.loads(row[0])
        if data is not None:
            with self.tx():
                seq = self.event(rid, path, kind, **data)
                self.db.execute(
                    "INSERT INTO decisions VALUES(?,?,?,?,?)",
                    (rid, path, kind, canonical(data), seq),
                )
        return data

    def finish_node(self, rid, path, result):
        with self.tx():
            current = self.node(rid, path)
            if current["record"]:
                return self.result(current)
            key = self.artifact(result["value"])
            body = {k: v for k, v in result.items() if k != "value"}
            body["cc"] = current["charged"]
            body["seq"] = self.event(
                rid,
                path,
                "finish",
                state=body["state"],
                verdict=body["accepted"],
                output=key,
            )
            body["output_hash"] = key
            self.db.execute(
                "UPDATE nodes SET state=?,finish=?,output_hash=?,record=?,result=? WHERE rid=? AND path=?",
                (
                    body["state"],
                    time.time(),
                    key,
                    canonical(body),
                    digest(body),
                    rid,
                    path,
                ),
            )
        return {**body, "value": result["value"]}

    def result(self, row):
        data = (
            row["record"]
            if isinstance(row["record"], dict)
            else json.loads(row["record"])
        )
        if digest(data) != row["result"] or data["output_hash"] != row["output_hash"]:
            raise Corrupt("Changed execution record")
        return {
            **data,
            "cc": row["charged"],
            "value": self.read_artifact(row["output_hash"]),
        }

    def attempts(self, rid, path):
        return self.db.execute(
            "SELECT * FROM attempts WHERE rid=? AND path=? ORDER BY ordinal",
            (rid, path),
        ).fetchall()

    def unsettled(self, rid):
        return self.db.execute(
            "SELECT * FROM attempts WHERE rid=? AND state IN ('active','unknown')",
            (rid,),
        ).fetchall()

    def bookmark(self, attempt, owner, data):
        with self.tx():
            if (
                self.db.execute(
                    "UPDATE attempts SET checkpoint=? WHERE id=? AND owner=? AND state='active'",
                    (canonical(data), attempt, owner),
                ).rowcount
                != 1
            ):
                raise Busy("Stale attempt")

    def uncertain(self, attempt, owner, reason):
        with self.tx():
            if (
                self.db.execute(
                    "UPDATE attempts SET state='unknown',reason=? WHERE id=? AND owner=? AND state='active'",
                    (reason, attempt["id"], owner),
                ).rowcount
                != 1
            ):
                raise Busy("Stale attempt")
            self.event(
                attempt["rid"],
                attempt["path"],
                "unknown",
                attempt=attempt["id"],
                reason=reason,
            )

    def adopt(self, attempt, owner):
        with self.tx():
            self.db.execute(
                "UPDATE attempts SET state='active',owner=?,lease=? WHERE id=? AND state IN ('active','unknown')",
                (owner, time.time() + 30, attempt["id"]),
            )
            self.event(
                attempt["rid"], attempt["path"], "recover", attempt=attempt["id"]
            )

    def settle(self, attempt, owner, payload):
        """Account the full receipt even when the output fails validation."""
        aid = attempt["id"]
        rid, path = attempt["rid"], attempt["path"]
        receipt = payload.get("receipt", {})
        fee = integer(receipt.get("cc", 0))
        key = receipt.get("id", aid)
        if not isinstance(key, str) or not key:
            raise ValueError("Missing receipt identity")
        with self.tx():
            prior = self.db.execute(
                "SELECT * FROM receipts WHERE id=? OR attempt=?", (key, aid)
            ).fetchall()
            if prior:
                if (
                    len(prior) == 1
                    and prior[0]["attempt"] == aid
                    and prior[0]["id"] == key
                    and prior[0]["digest"] == digest(payload)
                ):
                    return
                raise Corrupt("Receipt conflicts with a settled operation")
            if (
                self.db.execute(
                    """UPDATE attempts SET state=?,finish=?,cost=?,result=?,lease=NULL
                     WHERE id=? AND owner=? AND state='active'""",
                    (
                        payload["state"],
                        time.time(),
                        fee,
                        canonical(payload),
                        aid,
                        owner,
                    ),
                ).rowcount
                != 1
            ):
                raise Busy("Attempt is no longer current")
            self.db.execute(
                "INSERT INTO receipts VALUES(?,?,?,?,?)",
                (key, aid, digest(payload), canonical(receipt), fee),
            )
            self.db.execute(
                "UPDATE runs SET reserved=reserved-?,charged=charged+?,updated=? WHERE rid=?",
                (attempt["ceiling"], fee, time.time(), rid),
            )
            for stage in json.loads(attempt["scopes"]):
                self.db.execute(
                    "UPDATE nodes SET reserved=reserved-?,charged=charged+? WHERE rid=? AND path=?",
                    (attempt["ceiling"], fee, rid, stage),
                )
            self.db.execute(
                """INSERT INTO stats VALUES(?,?,1,?,?,?,?) ON CONFLICT(worker,action) DO UPDATE SET
                    attempts=attempts+1,successful=successful+excluded.successful,accepted=accepted+excluded.accepted,
                    seconds=seconds+excluded.seconds,cc=cc+excluded.cc""",
                (
                    attempt["worker"],
                    attempt["action"],
                    int(payload["success"]),
                    int(payload["accepted"]),
                    time.time() - attempt["start"],
                    fee,
                ),
            )
            self.event(
                rid,
                path,
                "settled",
                attempt=aid,
                cc=fee,
                receipt=key,
                validation=payload.get("checks", []),
            )
            if fee > attempt["ceiling"] and not self.run(rid)["scope"]["actions"][
                attempt["action"]
            ].get("external_billing"):
                self.db.execute("UPDATE runs SET requested='pause' WHERE rid=?", (rid,))
                self.event(rid, path, "ceiling_violation", attempt=aid, cc=fee)

    def inspect(self, rid, *, detail=True, path=None):
        r = self.run(rid)
        where = "rid=?"
        args = (rid,)
        if path:
            where += " AND (path=? OR substr(path,1,length(?)+1)=?||'/')"
            args += (path, path, path)
        for table, fields, order in (
            ("nodes", ("record",), "start"),
            ("attempts", ("result", "checkpoint", "resources", "scopes"), "start"),
            ("events", ("data",), "seq"),
            ("decisions", ("body",), "seq"),
            ("snapshots", (), "created"),
        ):
            if not detail and table not in ("nodes", "attempts"):
                continue
            rows = [
                dict(x)
                for x in self.db.execute(
                    f"SELECT * FROM {table} WHERE {where} ORDER BY {order}", args
                )
            ]
            for row in rows:
                for k in fields:
                    if row[k] is not None:
                        row[k] = json.loads(row[k])
                if detail and table == "nodes" and row["record"]:
                    row["record"] = self.result(row)
            r[table] = rows
        if detail:
            r["receipts"] = [
                {**dict(x), "body": json.loads(x["body"])}
                for x in self.db.execute(
                    f"SELECT * FROM receipts WHERE attempt IN (SELECT id FROM attempts WHERE {where})",
                    args,
                )
            ]
        return r
