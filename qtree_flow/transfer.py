"""Move quiescent project state. Source and destination stay frozen until explicit activation."""

from .journal import TERMINAL, Busy, Corrupt, Journal
from .policies import digest


def export_project(directory, project):
    with Journal(directory) as j, j.tx():
        rows = []

        def fetch(table, clause, values):
            return [
                dict(x)
                for x in j.db.execute(f"SELECT * FROM {table} WHERE {clause}", values)
            ]

        for run in fetch("runs", "project=?", (project,)):
            rid = run["rid"]
            j.run(rid)
            if (
                j.unsettled(rid)
                or run["reserved"]
                or run["state"] not in TERMINAL | {"paused", "preview"}
            ):
                raise Busy("Settle and pause active workflows before relocation")
            if run["parent"] and run["state"] not in TERMINAL:
                raise Busy("Finish the parent run before relocation")
            j.db.execute("UPDATE runs SET frozen=1 WHERE rid=?", (rid,))
            run.update(frozen=1, owner=None)
            packet = dict(runs=[run])
            for table in (
                "nodes",
                "attempts",
                "signals",
                "snapshots",
                "events",
                "decisions",
                "tails",
            ):
                packet[table] = fetch(table, "rid=?", (rid,))
            packet["receipts"] = fetch(
                "receipts", "attempt IN (SELECT id FROM attempts WHERE rid=?)", (rid,)
            )
            keys = {row["input_hash"] for row in packet["nodes"] + packet["attempts"]}
            keys.update(x["hash"] for x in packet["snapshots"])
            keys.update(x["recipe"] for x in packet["tails"])
            for row in packet["nodes"]:
                if row["record"]:
                    rec = j.result(row)
                    keys.add(row["output_hash"])
                    if "group" in rec:
                        keys.add(rec["group"])
            packet["artifacts"] = {key: j.read_artifact(key) for key in keys}
            rows.append(packet)
        return dict(
            schema=1, project=project, records=rows, digest=digest([project, rows])
        )


def import_project(directory, project, data):
    if (
        data.get("schema") != 1
        or data["project"] != project
        or digest([project, data["records"]]) != data["digest"]
    ):
        raise Corrupt("Changed transfer archive")
    with Journal(directory) as j, j.tx():
        for packet in data["records"]:
            (run,) = packet["runs"]
            rid = run["rid"]
            if (
                run["project"] != project
                or not run["frozen"]
                or run["reserved"]
                or run["state"] not in TERMINAL | {"paused", "preview"}
            ):
                raise Corrupt("Unexpected workflow in transfer")
            for sha, value in packet["artifacts"].items():
                if j.artifact(value) != sha:
                    raise Corrupt("Artifact digest mismatch")
            for table in (
                "runs",
                "nodes",
                "attempts",
                "receipts",
                "signals",
                "snapshots",
                "events",
                "decisions",
                "tails",
            ):
                columns = [c[1] for c in j.db.execute(f"PRAGMA table_info({table})")]
                if table == "events":
                    columns.remove("seq")
                for row in packet[table]:
                    if row.get("rid", rid) != rid:
                        raise Corrupt("Run identity mismatch")
                    j.db.execute(
                        "INSERT INTO "
                        + table
                        + "("
                        + ",".join(columns)
                        + ") VALUES("
                        + ",".join("?" for _ in columns)
                        + ")",
                        tuple(row[c] for c in columns),
                    )
            j.run(rid)
            if j.unsettled(rid):
                raise Corrupt("Unsettled receipt")
            for row in packet["nodes"]:
                if row["record"]:
                    j.result(row)
            j.event(rid, "root", "relocated", archive=data["digest"])


def activate(directory, project):
    with Journal(directory) as j, j.tx():
        j.db.execute(
            "UPDATE runs SET frozen=0 WHERE project=? AND parent IS NULL", (project,)
        )
