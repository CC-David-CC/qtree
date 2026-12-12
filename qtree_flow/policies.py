"""Pure, replayable validation and join decisions. No model calls or implicit voting."""

from __future__ import annotations

import hashlib
import json
import math
from collections import defaultdict
from dataclasses import dataclass
from typing import Any


def canonical(x: Any) -> str:
    return json.dumps(
        x, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":")
    )


def digest(x: Any) -> str:
    return hashlib.sha256(canonical(x).encode()).hexdigest()


def number(n, *, positive=False):
    if (
        type(n) not in (int, float)
        or not math.isfinite(n)
        or n < 0
        or positive
        and n == 0
    ):
        raise ValueError("Expected a finite nonnegative number")
    return n


def integer(n, *, positive=False):
    if type(n) is not int or n < (1 if positive else 0):
        raise ValueError("Expected a nonnegative integer")
    return n


def one_rule(rule):
    if isinstance(rule, str):
        return rule, None
    if not isinstance(rule, dict) or len(rule) != 1:
        raise ValueError("Use one policy operator per object")
    return next(iter(rule.items()))


def check_policy(rule):
    op, arg = one_rule(rule)
    if op in ("and", "or"):
        if not isinstance(arg, list) or not arg:
            raise ValueError("Expected a nonempty list of policies")
        for item in arg:
            check_policy(item)
    elif op == "not":
        check_policy(arg)
    elif op in ("quorum", "minimum"):
        integer(arg, positive=True)
    elif op in ("percent", "weighted"):
        if number(arg, positive=True) > 100:
            raise ValueError("Percentage exceeds 100")
    elif op in ("roles", "workers", "required"):
        if (
            not isinstance(arg, list)
            or not arg
            or not all(isinstance(v, str) and v for v in arg)
        ):
            raise ValueError("Expected a list of required names")
    elif (
        op
        not in (
            "any",
            "first_valid",
            "first_success",
            "all",
            "majority",
            "consensus",
            "best",
            "cheapest",
            "gather",
        )
        or arg is not None
    ):
        raise ValueError(f"Unknown or malformed acceptance rule {op}")


@dataclass(frozen=True)
class Decision:
    # None means even a single additional completion might affect the decision.
    accepted: bool | None
    indices: tuple[int, ...]
    reason: str
    valid: int
    finished: int
    total: int
    conflict: bool


def decide(policy, records, *, weights=None) -> Decision:
    """records use logical order, with None for outstanding work and seq for finish order."""
    check_policy(policy)
    n = len(records)
    weights = [1] * n if weights is None else weights
    if len(weights) != n:
        raise ValueError("One weight per logical result")
    for w in weights:
        number(w, positive=True)
    done = [i for i, r in enumerate(records) if r is not None]
    valid = [
        i
        for i in done
        if records[i]["accepted"]
        and records[i].get("valid", True)
        and records[i].get("state") != "skipped"
    ]
    pending = n - len(done)
    groups = defaultdict(list)
    for i in valid:
        groups[canonical(records[i]["value"])].append(i)

    def by_finish(i):
        return records[i].get("seq", i), i

    def threshold(k):
        ok = True if len(valid) >= k else False if len(valid) + pending < k else None
        return ok, sorted(valid, key=by_finish)[:k]

    def evaluate(rule):
        op, arg = one_rule(rule)
        if op in ("and", "or"):
            results = [evaluate(x) for x in arg]
            values = [v for v, _ in results]
            if op == "or":
                return next(
                    ((v, ids) for v, ids in results if v is True),
                    (None if None in values else False, []),
                )
            return (
                False if False in values else None if None in values else True,
                sorted({i for _, ids in results for i in ids}),
            )
        if op == "not":
            v, _ = evaluate(arg)
            return (None if v is None else not v), valid
        if op == "gather":
            return (None if pending else True), done
        if op == "all":
            return threshold(n)
        if op in ("first_valid", "any"):
            return threshold(1)
        if op == "first_success":
            successes = [
                i
                for i in done
                if records[i]["success"] and records[i].get("state") != "skipped"
            ]
            if successes:
                return True, [min(successes, key=by_finish)]
            return (None if pending else False), []
        if op in ("minimum", "quorum", "percent"):
            return threshold(math.ceil(arg * n / 100) if op == "percent" else arg)
        if op in ("roles", "required", "workers"):
            field = {"roles": "role", "workers": "worker", "required": "id"}[op]
            chosen = []
            for name in arg:
                choices = [i for i in valid if records[i].get(field) == name]
                if not choices:
                    return (None if pending else False), []
                chosen.append(min(choices, key=by_finish))
            return True, chosen
        if op in ("best", "cheapest"):
            if pending or not valid:
                return (None if pending else False), []

            def rank(i):
                return (
                    -records[i].get("score", 0) if op == "best" else records[i]["cc"],
                    i,
                )

            return True, [min(valid, key=rank)]
        if op == "consensus":
            return (
                False
                if len(groups) > 1 or len(valid) != len(done)
                else None
                if pending
                else bool(valid)
            ), valid
        # Votes use the full electorate, including absent and invalid responses.
        units = weights if op == "weighted" else [1] * n
        goal = sum(units) * arg / 100 if op == "weighted" else n // 2 + 1
        available = sum(units[i] for i, r in enumerate(records) if r is None)
        votes = [(sum(units[i] for i in ids), ids) for ids in groups.values()]
        lead, ids = max(votes, default=(0, []), key=lambda pair: pair[0])
        if ids and lead >= goal:
            # At low weighted thresholds more than one value may qualify.
            # Use stable logical order after all contenders have settled.
            if goal * 2 <= sum(units) and pending:
                return None, []
            return True, ids
        return (None if pending and lead + available >= goal else False), []

    def agreement(rule):
        op, arg = one_rule(rule)
        if op in ("and", "or"):
            return any(agreement(part) for part in arg)
        if op == "not":
            return agreement(arg)
        return op in ("majority", "consensus", "weighted")

    accepted, ids = evaluate(policy)
    return Decision(
        accepted,
        tuple(sorted(set(ids))),
        canonical(policy),
        len(valid),
        len(done),
        n,
        len(groups) > 1 and agreement(policy),
    )


TYPES = {
    "string": str,
    "integer": int,
    "number": (float, int),
    "boolean": bool,
    "array": list,
    "object": dict,
    "null": type(None),
}


def check_shape(schema):
    if isinstance(schema, str):
        schema = {"type": schema}
    if (
        not isinstance(schema, dict)
        or schema.keys()
        - {"type", "required", "properties", "items", "enum", "additionalProperties"}
        or schema.get("type") not in TYPES
    ):
        raise ValueError("Unsupported output schema")
    if "enum" in schema and (
        not isinstance(schema["enum"], list) or not schema["enum"]
    ):
        raise ValueError("Supply a nonempty enumeration")
    if "items" in schema:
        if schema["type"] != "array":
            raise ValueError("Only arrays have items")
        check_shape(schema["items"])
    if schema.keys() & {"required", "properties", "additionalProperties"}:
        if (
            schema["type"] != "object"
            or not isinstance(schema.get("required", []), list)
            or not all(isinstance(x, str) for x in schema.get("required", []))
            or type(schema.get("additionalProperties", True)) is not bool
            or not isinstance(schema.get("properties", {}), dict)
        ):
            raise ValueError("Invalid object schema")
        for sub in schema.get("properties", {}).values():
            check_shape(sub)


def shaped(value, schema):
    schema = {"type": schema} if isinstance(schema, str) else schema
    kind = schema["type"]
    if (
        not isinstance(value, TYPES[kind])
        or kind in ("integer", "number")
        and type(value) is bool
    ):
        return False
    if "enum" in schema and canonical(value) not in map(canonical, schema["enum"]):
        return False
    if kind == "object":
        props = schema.get("properties", {})
        return (
            all(key in value for key in schema.get("required", []))
            and (schema.get("additionalProperties", True) or set(value) <= set(props))
            and all(shaped(value[k], s) for k, s in props.items() if k in value)
        )
    if kind == "array" and "items" in schema:
        return all(shaped(el, schema["items"]) for el in value)
    return True


def check_validator(rule):
    op, arg = one_rule(rule)
    if op in ("and", "or"):
        if not isinstance(arg, list) or not arg:
            raise ValueError("Supply a list of validators")
        for sub in arg:
            check_validator(sub)
    elif op == "not":
        check_validator(arg)
    elif op == "schema":
        check_shape(arg)
    elif op == "confidence":
        if number(arg) > 1:
            raise ValueError("Confidence must be in [0,1]")
    elif op in ("nonempty", "evidence", "tests", "human", "model"):
        if arg is not None:
            raise ValueError("Unexpected validation argument")
    elif op == "custom":
        if not isinstance(arg, str) or not arg:
            raise ValueError("Expected a registered validator name")
    elif op != "exact" or isinstance(rule, str):
        raise ValueError("Unknown validation rule " + str(op))


def validate(rule, value, info, env, custom):
    """Only trusted adapters may issue verification evidence. Never trust an answer's self-rating."""
    from .spec import resolve

    check_validator(rule)
    checks = []

    def apply(item):
        op, arg = one_rule(item)
        if op in ("and", "or"):
            results = [apply(i) for i in arg]
            return all(results) if op == "and" else any(results)
        if op == "not":
            return not apply(arg)
        if op == "exact":
            passed = canonical(value) == canonical(resolve(arg, env))
        elif op == "nonempty":
            passed = bool(value.strip()) if isinstance(value, str) else bool(value)
        elif op == "schema":
            passed = shaped(value, arg)
        elif op == "custom":
            passed = custom[arg](value, info, env) is True
        elif op == "confidence":
            passed = info.get("confidence", -1) >= arg
        elif op == "evidence":
            passed = bool(info.get("evidence")) and info.get("verified") is True
        else:
            passed = info.get(op) is True
        checks.append({"rule": op, "passed": passed})
        return passed

    return apply(rule), checks
