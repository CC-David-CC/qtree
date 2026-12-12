"""Export a fixed set of non-identifying counters from private, audited flow traces."""

import argparse
import json
from pathlib import Path

SAMPLES = (
    "fix",
    "build",
    "health",
    "research",
    "review",
    "review-feature",
    "research-mixed",
    "research-mixed2",
    "research-cpu",
    "research-cpu-bound",
    "seed0",
    "seed1",
    "seed2",
    "seed3",
)


def report(directory):
    output = {}
    turns = set()
    for label in SAMPLES:
        r = json.loads((directory / (label + ".trace")).read_text())
        if r["state"] != "completed" or r["reserved"] != 0:
            raise ValueError("Unsettled sample")
        values = {
            "charged_cc": 0,
            "calls": 0,
            "declines": 0,
            "local_disk": 0,
            "host_ram": 0,
            "resident": 0,
            "evaluated": 0,
            "accepted": 0,
        }
        receipts = {item["attempt"]: item for item in r["receipts"]}
        for a in r["attempts"]:
            if a["action"] != "generate":
                continue
            if a["id"] in turns:
                raise ValueError("Duplicate generation")
            turns.add(a["id"])
            row = receipts[a["id"]]
            body = row["body"]
            if (
                body["cc"] != a["cost"]
                or row["cost"] != a["cost"]
                or body["requests"] != 1
                or body["pending"]
                or body["turn"] != a["id"]
                or body["workers"] != [a["worker"]]
            ):
                raise ValueError("Receipt mismatch")
            if body["completed"] != 1:
                if a["cost"] or a["checkpoint"].get("code") != "checkpoint_mismatch":
                    raise ValueError("Unexpected non-completion")
                values["declines"] += 1
                continue
            values["charged_cc"] += body["cc"]
            values["calls"] += 1
            for k in ("local_disk", "host_ram", "resident", "evaluated", "accepted"):
                values[k] += body[k]
        if values["charged_cc"] != r["charged"]:
            raise ValueError("Unaccounted charges")
        answer = r["result"]["value"]
        if isinstance(answer, dict):
            values["checked_citations"] = sum(
                1 for f in answer.get("findings", []) if f["citation"] == "verified"
            )
            values["passed_tests"] = sum(
                x["tests"] or 0
                for x in answer.get("suite", []) + answer.get("checks", [])
                if x["passed"]
            )
        if any(type(n) is not int or n < 0 for n in values.values()):
            raise ValueError("Invalid counter")
        output[label] = values
    return {
        "schema": 1,
        "samples": output,
        "total_cc": sum(s["charged_cc"] for s in output.values()),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    print(json.dumps(report(parser.parse_args().directory), indent=2, sort_keys=True))
