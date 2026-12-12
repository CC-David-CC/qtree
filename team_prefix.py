"""Verify the complete chain from a GPU instruction receipt to a single CPU fork."""

import re
from uuid import UUID, uuid5

MIB = 1 << 20
DELTA_LIMIT = 512


def source(groups, workers, gpu, warm, copies):
    if not workers or len(workers) != 1 or warm or not copies:
        raise ValueError(
            "Choose one remote CPU with --on HOST and allow copies without CPU warming"
        )
    sources = groups.get(workers[0], {}).get("prefix_sources", [])
    if not gpu and len(sources) == 1:
        gpu = sources[0]
    if not gpu or gpu not in sources:
        raise ValueError(
            "No approved GPU preparation route. Preview without --gpu-prepare."
        )
    return gpu


def move_id(preparation):
    return str(uuid5(UUID(preparation), "pcc-side-v1"))


def sha(value):
    return isinstance(value, str) and bool(re.fullmatch("[0-9a-f]{64}", value))


def check(job, row):
    proof = row.get("side_proof") or {}
    if not (
        sha(row.get("receipt_hash")) and row.get("slot") and sha(proof.get("prefix"))
    ):
        raise ValueError("Missing settled prefix receipt")
    restored = sum(row[k] for k in ("resident", "host_ram", "local_disk"))
    shared = proof["shared"]
    if not (
        type(shared) is int and 0 < shared <= 1151 and proof["base"] == job["saved"]
    ):
        raise ValueError("Incorrect GPU instruction length")
    if job.get("prepare_for"):
        if not (
            proof["mode"] == "prepare"
            and proof["destination"] == job["prepare_for"]
            and proof["question"] == 0
            and restored == job["saved"]
            and row["evaluated"] == shared
            and row["accepted"] == 0
            and 0 < proof["size"] < proof["full"] <= 6144 * MIB
            and sha(proof["sha"])
        ):
            raise ValueError("GPU did not prepare the exact shared instructions")
    elif not (
        proof["mode"] == "question"
        and proof["move"] == job["prepared"]
        and proof["prefix"] == job["prefix"]
        and shared == job["shared"]
        and restored == job["saved"] + shared
        and type(proof["question"]) is int
        and row["evaluated"] == proof["question"] > 0
    ):
        raise ValueError("CPU did not evaluate exactly its own question")


def delivery(job, receipt):
    if not (
        receipt["job"] == job["job"] == move_id(job["preparation"])
        and receipt["turn"] == job["anchor"]
        and receipt["thread"] == job["parent"]
        and receipt["preparation"] == job["preparation"]
        and receipt["target"] == job["target"]
        and receipt["source"] == job["source"]
        and receipt["prefix"] == job["prefix"]
        and receipt["tokens"] == job["tokens"]
        and receipt["payload_bytes"]
        == job["size"]
        < job["full"]
        == receipt["full_bytes"]
        and receipt["transfer_cc"] == (job["size"] + MIB - 1) // MIB <= job["limit"]
        and receipt["charged_cc"]
        == (receipt["transfer_cc"] if receipt["status"] == "posted" else 0)
    ):
        raise ValueError("Transfer does not match the GPU receipt")
