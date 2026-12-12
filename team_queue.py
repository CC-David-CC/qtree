"""Home-owned durable assignments. One recorded paid request per part."""

import json
import time
import uuid

import team_store as db

LEASE = 90
PREFERENCE = 18


def profile(project, s):
    return {
        "project": project,
        "base": s["base"],
        "paths": s["paths"],
        "checks": s["checks"],
        "parts": s["parts"],
        "exchange": s["exchange"],
        "writers": s["writers"],
    }


def register(project, writer):
    import team_git

    policy = db.get("project", project, {})
    if writer not in policy.get("writers", []):
        raise ValueError("Writer not registered for project")
    return profile(project, team_git.snapshot(policy, "edit"))


def offer(run):
    s = run.s["snapshot"]
    approved = profile(run.s["project"], s)
    writers = approved["writers"]
    with db.database() as con:
        for i, name in enumerate(approved["paths"]):
            part = f"part-{i}"
            data = {
                "rid": run.rid,
                "part": part,
                "profile": approved,
                "path": name,
                "prompt": run.s["question"],
                "target": run.s["gpu"],
                "price": run.s["prices"][run.s["gpu"]],
                "preferred": writers[i % len(writers)],
                "proof": db.digest(run.s),
            }
            con.execute(
                """INSERT OR IGNORE INTO tasks(run,part,project,created,body,state)
                    VALUES(?,?,?,?,?,'waiting')""",
                (run.rid, part, approved["project"], time.time(), json.dumps(data)),
            )
    return records(run.rid)


def records(rid):
    with db.database() as con:
        return [
            dict(r)
            for r in con.execute(
                "SELECT * FROM tasks WHERE run=? ORDER BY part", (rid,)
            )
        ]


def eligible(row, writer, consent, now):
    body = json.loads(row["body"])
    if (
        writer not in body["profile"]["writers"]
        or db.digest(body["profile"]) != consent
    ):
        return False
    if row["state"] in ("writing", "reconcile"):
        # Only the original writer can reconcile an in-flight submission.
        return row["writer"] == writer and row["until"] <= now
    if row["state"] == "waiting":
        return now - row["created"] >= PREFERENCE or writer == body["preferred"]
    return row["state"] in ("leased", "testing") and row["until"] <= now


def rpc(
    op,
    writer,
    project,
    consent=None,
    rid=None,
    part=None,
    lease=None,
    receipt=None,
    sha=None,
    error=None,
):
    if op == "profile":
        return register(project, writer)
    now = time.time()
    with db.database() as con:
        con.execute("BEGIN IMMEDIATE")
        if op == "pull":
            rows = con.execute(
                """SELECT tasks.* FROM tasks JOIN runs ON runs.id=tasks.run
                WHERE project=? AND runs.state IN ('running','settling') AND runs.stop=0
                AND tasks.state IN ('waiting','leased','writing','testing','reconcile') ORDER BY tasks.created,part""",
                (project,),
            )
            for row in rows:
                if not eligible(row, writer, consent, now):
                    continue
                data = json.loads(row["body"])
                token = uuid.uuid4().hex
                state = "leased" if row["state"] == "waiting" else row["state"]
                con.execute(
                    "UPDATE tasks SET writer=?,lease=?,until=?,state=? WHERE run=? AND part=?",
                    (writer, token, now + LEASE, state, row["run"], row["part"]),
                )
                return dict(
                    data,
                    lease=token,
                    state=state,
                    receipt=json.loads(row["receipt"] or "null"),
                )
            return None
        row = con.execute(
            "SELECT * FROM tasks WHERE run=? AND part=? AND project=?",
            (rid, part, project),
        ).fetchone()
        if not row or row["writer"] != writer or not lease or row["lease"] != lease:
            raise ValueError("Wrong task or stale lease")
        run = con.execute("SELECT * FROM runs WHERE id=?", (rid,)).fetchone()
        task = json.loads(row["body"])
        if (
            task["proof"] != run["proof"]
            or db.digest(json.loads(run["spec"])) != run["proof"]
        ):
            raise ValueError("Approval changed")
        if op == "return" and row["state"] == "posted" and sha == row["sha"]:
            return "posted"
        if row["until"] <= now or row["state"] in (
            "posted",
            "failed",
            "uncertain",
            "skipped",
        ):
            raise ValueError("Expired or closed lease")
        state = row["state"]
        stopped = run["stop"] or run["state"] not in db.ACTIVE
        if (
            op == "start"
            and state in ("leased", "writing", "reconcile")
            and not stopped
        ):
            if state != "writing":
                # Claim the inference slot in the same transaction as the paid fence.
                busy = con.execute(
                    """SELECT COUNT(*) FROM tasks t JOIN runs r ON t.run=r.id
                    WHERE t.state='writing' AND json_extract(t.body,'$.target')=?
                    AND r.state in ('running','settling')""",
                    (task["target"],),
                ).fetchone()[0]
                if busy >= min(4, json.loads(run["spec"]).get("gpu_slots", 1)):
                    return "busy"
            state = "writing"
        elif op == "proposal" and state == "writing":
            if (
                not isinstance(receipt, dict)
                or receipt.get("target") != task["target"]
                or receipt.get("state") != "done"
                or type(receipt.get("cc")) != int
                or receipt["cc"] < 0
            ):
                raise ValueError("Missing settled proposal")
            for field in ("job", "turn"):
                uuid.UUID(receipt[field])
            if not isinstance(receipt["answer"], str) or len(receipt["answer"]) > 32000:
                raise ValueError("Invalid proposal")
            receipt = dict(receipt, author=writer)
            con.execute(
                "UPDATE tasks SET receipt=? WHERE run=? AND part=?",
                (json.dumps(receipt), rid, part),
            )
            state = "skipped" if receipt["answer"].strip() == "{}" else "testing"
        elif op == "return" and error:
            state = "uncertain" if state in ("writing", "reconcile") else "failed"
            con.execute(
                "UPDATE tasks SET error=? WHERE run=? AND part=?",
                (str(error)[:200], rid, part),
            )
        elif op == "return" and state == "testing" and not stopped:
            import re

            if not re.fullmatch("[a-f0-9]{40}", sha or ""):
                raise ValueError("Expected a task commit")
            con.execute(
                "UPDATE tasks SET sha=? WHERE run=? AND part=?", (sha, rid, part)
            )
            state = "posted"
        elif op != "heartbeat":
            raise ValueError("Task state changed")
        con.execute(
            "UPDATE tasks SET state=?,until=? WHERE run=? AND part=?",
            (state, now + LEASE, rid, part),
        )
        return "stop" if stopped else state


def reconcile(rid):
    """Local operator only. Reconnect to the original journals, never replace them."""
    run = db.read(rid)
    if (
        run["state"] != "paused"
        or run["stop"]
        or run.get("archived")
        or not run["work"].get("tasks")
    ):
        raise ValueError("Select a paused writer run on its home")
    with db.database() as con:
        con.execute("BEGIN IMMEDIATE")
        rows = con.execute(
            "SELECT part,state FROM tasks WHERE run=?", (rid,)
        ).fetchall()
        if not any(r["state"] == "uncertain" for r in rows):
            raise ValueError("No unconfirmed writer")
        if con.execute(
            "SELECT 1 FROM registry WHERE kind='frozen' AND name=? AND data='true'",
            (run["spec"]["project"],),
        ).fetchone():
            raise ValueError("Frozen project")
        run["work"].pop("error", None)
        changed = con.execute(
            "UPDATE runs SET state='queued',work=? WHERE id=? AND state='paused' AND stop=0",
            (json.dumps(run["work"]), rid),
        )
        if changed.rowcount != 1:
            raise ValueError("Run changed")
        con.execute(
            "UPDATE tasks SET state='reconcile',until=0,error=NULL,lease=NULL WHERE run=? AND state='uncertain'",
            (rid,),
        )
    return db.read(rid)
