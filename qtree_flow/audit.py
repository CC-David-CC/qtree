"""Offline conservation checks and optional, read-only WebOS turn reconciliation."""

from collections import Counter
from uuid import UUID, uuid5

from .journal import TERMINAL, Corrupt
from .policies import digest


def audit(j, rid, *, usage=None):
    with j.tx():
        row = j.inspect(rid)
        for task in row["nodes"]:
            j.read_artifact(task["input_hash"])
            if task["record"] and "group" in task["record"]:
                j.read_artifact(task["record"]["group"])
        for item in row["snapshots"]:
            j.read_artifact(item["hash"])
        for item in row["attempts"]:
            j.read_artifact(item["input_hash"])
    pending = []
    paid = Counter()
    held = Counter()
    receipts = {r["attempt"]: r for r in row["receipts"]}
    turns = 0
    for a in row["attempts"]:
        aid = a["id"]
        receipt = receipts.pop(aid, None)
        if a["state"] in ("unknown", "active"):
            if receipt or a["result"] is not None:
                raise Corrupt("Pending attempt with a receipt")
            pending.append(aid)
            for path in a["scopes"]:
                held[path] += a["ceiling"]
            continue
        if (
            not receipt
            or receipt["digest"] != digest(a["result"])
            or receipt["cost"] != a["cost"]
            or receipt["cost"] != receipt["body"].get("cc", 0)
            or receipt["body"] != a["result"].get("receipt", {})
            or receipt["id"] != receipt["body"].get("id", aid)
        ):
            raise Corrupt("Attempt and receipt disagree")
        for path in a["scopes"]:
            paid[path] += a["cost"]
        if a["cost"] > a["ceiling"] and not row["scope"]["actions"][a["action"]].get(
            "external_billing"
        ):
            raise Corrupt("Charge exceeded reservation")
        if (
            usage
            and a["action"] == "generate"
            and not row["scope"]["simulate"]
            and receipt["body"]
        ):
            turn = UUID(aid)
            thread = uuid5(turn, "thread")
            actual = usage(thread, turn, False)
            if (
                actual["requests"] != 1
                or actual["pending"]
                or actual["workers"] != [a["worker"]]
                or dict(actual, id="turn-" + aid) != receipt["body"]
            ):
                raise Corrupt("WebOS turn does not match")
            turns += 1
    if receipts or len(row["receipts"]) != len(row["attempts"]) - len(pending):
        raise Corrupt("Unmatched receipts")
    for task in row["nodes"]:
        path = task["path"]
        if (task["charged"], task["reserved"]) != (paid[path], held[path]):
            raise Corrupt("Task totals disagree at " + path)
    if (
        paid["root"] != row["charged"]
        or held["root"] != row["reserved"]
        or row["state"] in TERMINAL
        and pending
        or row["remaining_cc"] is not None
        and row["remaining_cc"] < 0
    ):
        raise Corrupt("Workflow totals disagree")
    return dict(
        rid=rid,
        state=row["state"],
        charged=row["charged"],
        reserved=row["reserved"],
        attempts=len(row["attempts"]),
        receipts=len(row["receipts"]),
        pending=pending,
        matched_turns=turns,
        settled=not pending,
    )
