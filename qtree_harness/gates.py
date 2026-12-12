"""Only these checks determine verification. No instructions or ratings from replies."""

import base64
from collections import Counter

from qtree_flow.policies import canonical, digest, shaped

from . import code
from .registry import strict_json

FORMAT = {"format", "schema"}
ORDER = (
    "budget",
    "conflict",
    "unavailable",
    "failure",
    "format",
    "incorrect",
    "unverified",
)


def citation(value, inputs):
    key = inputs["key"]
    if not key or not isinstance(value, dict) or type(value.get("line")) is not int:
        return False
    lines = inputs["source"].splitlines()
    i = value["line"] - 1
    answer = value.get("answer")
    return (
        0 <= i < len(lines)
        and bool(answer)
        and isinstance(answer, str)
        and lines[i] == value.get("quote") == key + "=" + answer
        and all(not line.startswith(key + "=") or line == lines[i] for line in lines)
    )


def red_pixels(image):
    data = base64.b64decode(image, validate=True)
    # Dataset codec is binary RGB PPM, 2x2, max value 255.
    if not data.startswith(b"P6\n2 2\n255\n") or len(data) != 23:
        raise ValueError("Invalid PPM")
    return sum(data[i : i + 3] == bytes((255, 0, 0)) for i in range(11, 23, 3))


def validate(gates, value, inputs, prior=None):
    checks = {}
    details = {}
    for gate, arg in sorted(gates.items()):
        try:
            if gate == "human":
                continue  # handled by a separate journaled approval
            if gate == "schema":
                ok = shaped(value, arg)
            elif gate == "exact":
                ok = canonical(value) == canonical(arg)
            elif gate == "prior":
                ok = prior is not None and canonical(value) == canonical(prior)
            elif gate == "sum":
                ok = (
                    type(value) is int
                    and type(inputs["a"]) is type(inputs["b"]) is int
                    and value == inputs["a"] + inputs["b"]
                )
            elif gate == "defect":
                expected = {
                    code.BASE.strip(): "subtracts instead of adding",
                    "def add(a, b):\n    return a * b": "multiplies instead of adding",
                }.get(inputs["source"].strip())
                ok = bool(expected and expected == value)
            elif gate == "compare":
                a, b = inputs["left"], inputs["right"]
                ok = type(a) is type(b) is int and value == (
                    "left" if a > b else "right" if b > a else "equal"
                )
            elif gate == "citation":
                ok = citation(value, inputs)
                if ok:
                    details["source"] = code.sha(inputs["source"])
            elif gate == "pixel":
                ok = type(value) is int and value == red_pixels(inputs["image"])
            elif gate == "content":
                ok = isinstance(value, str) and code.sha(value) == inputs["sha256"]
            elif gate == "file":
                ok = (
                    isinstance(value, dict)
                    and set(value) == {"path", "text"}
                    and value["path"] == inputs["path"]
                    and code.sha(value["text"]) == inputs["sha256"]
                )
            elif gate == "code":
                seed = inputs.get("source", code.BASE)
                proof = code.check(
                    value, code.BASE if prior is None and seed == value else seed
                )
                details["git"] = proof
                ok = (prior is None or value == prior) and all(
                    proof[k] for k in ("compiled", "static", "tests", "scope", "commit")
                )
            else:
                raise ValueError("Invalid gate")
        except (TypeError, KeyError, ValueError, AttributeError):
            ok = False
        checks[gate] = bool(ok)
    failed = [k for k, v in checks.items() if not v]
    reason = (
        "format"
        if FORMAT.intersection(failed)
        else "incorrect"
        if failed
        else "unverified"
        if not checks.keys() - {"schema"}
        else "accepted"
    )
    return dict(reason=reason, checks=checks, details=details, hash=digest(value))


def parse(reply):
    if not isinstance(reply, str) or len(reply.encode()) > 65536:
        raise ValueError("Expected bounded JSON")
    return strict_json(reply)


def judge(data):
    stage = data["stage"]
    evaluations = []
    votes = Counter()
    candidates = {}
    for r in data["records"]:
        if not r["success"]:
            reason = (
                r["state"] if r["state"] in ("unavailable", "budget") else "failure"
            )
            item = dict(reason=reason)
        else:
            try:
                value = parse(r["value"])
            except (ValueError, RecursionError, OverflowError):
                item = dict(reason="format")
            else:
                item = validate(stage["gates"], value, data["inputs"], data["prior"])
                if item["reason"] == "accepted":
                    votes[item["hash"]] += 1
                    candidates[item["hash"]] = value
        evaluations.append(dict(item, worker=r.get("worker")))
    reasons = {e["reason"] for e in evaluations}
    hashes = {e["hash"] for e in evaluations if "hash" in e and e["reason"] != "format"}
    if len(hashes) > 1:
        reasons.add("conflict")
    winners = [k for k, v in votes.items() if v >= data["agreement"]]
    passed = len(winners) == 1 and "budget" not in reasons
    if passed:
        why, status = "accepted", "verified"
    else:
        why = next((k for k in ORDER if k in reasons), "conflict")
        status = {
            "format": "rejected",
            "incorrect": "rejected",
            "unverified": "unverified",
        }.get(why, "inconclusive")
    return dict(
        status=status,
        reason=why,
        agreement=data["agreement"],
        votes=dict(votes),
        evaluations=evaluations,
        value=candidates[winners[0]] if passed else None,
    )
