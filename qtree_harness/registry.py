"""Versioned, data-only recipes. The caller selects the release channel."""

import json
from pathlib import Path

from qtree_flow.policies import canonical, check_shape, digest, integer, shaped
from qtree_flow.spec import name

ROOT = Path(__file__).resolve().parents[1] / "examples/harness"
ABI = 1
TEMPLATES = frozenset(
    [
        "extract",
        "transform",
        "investigate",
        "verify",
        "compare",
        "review",
        "implement",
        "test",
        "revise",
        "integrate",
        "report",
    ]
)
CHECKS = frozenset(
    [
        "exact",
        "schema",
        "citation",
        "content",
        "file",
        "sum",
        "compare",
        "defect",
        "code",
        "pixel",
        "prior",
        "human",
    ]
)
RECOVERY = {
    "format": "format",
    "incorrect": "alternate",
    "conflict": "independent",
    "unavailable": "reassign",
    "failure": "reassign",
}


def strict_json(text):
    def object_pairs(pairs):
        if len(dict(pairs)) != len(pairs):
            raise ValueError("Duplicate JSON field")
        return dict(pairs)

    result = json.loads(text, object_pairs_hook=object_pairs)
    canonical(result).encode()

    def depth(value, n):
        if n > 32:
            raise ValueError("JSON exceeds 32 levels")
        if isinstance(value, (dict, list)):
            for v in value.values() if isinstance(value, dict) else value:
                depth(v, n + 1)

    depth(result, 0)
    return result


def keys(obj, required, optional=()):
    if (
        not isinstance(obj, dict)
        or set(required) - obj.keys()
        or obj.keys() - set(required) - set(optional)
    ):
        raise ValueError(
            "Unexpected or missing fields. Required " + str(sorted(required))
        )


def bounded(val, limit, minimum=1):
    if not minimum <= integer(val) <= limit:
        raise ValueError(f"Expected integer between {minimum} and {limit}")
    return val


def validate(recipe):
    keys(
        recipe,
        [
            "abi",
            "id",
            "version",
            "category",
            "input",
            "stages",
            "execution",
            "recovery",
        ],
        ["when", "priority", "resources", "limitations"],
    )
    if integer(recipe["abi"]) != ABI:
        raise ValueError("Incompatible harness")
    name(recipe["id"])
    name(recipe["category"])
    integer(recipe["version"], positive=True)
    integer(recipe.get("priority", 0))
    contract = recipe["input"]
    check_shape(contract)
    if (
        not isinstance(contract, dict)
        or contract["type"] != "object"
        or contract.get("additionalProperties") is not False
    ):
        raise ValueError("Require a closed input object")
    fields = contract.get("properties", {})
    if not set(contract.get("required", [])) <= fields.keys():
        raise ValueError("Missing field contract")
    keys(recipe.get("when", {}), [], fields)
    resources = recipe.get("resources", {})
    keys(resources, [], ["processor", "memory", "disk", "context", "requires", "model"])
    for key in ("memory", "disk", "context"):
        integer(resources.get(key, 0))
    caps = resources.get("requires", [])
    if not isinstance(caps, list) or not all(isinstance(c, str) for c in caps):
        raise ValueError("Invalid capabilities")
    for key in ("processor", "model"):
        if key in resources and not isinstance(resources[key], str):
            raise ValueError("Invalid worker class")
    x = recipe["execution"]
    keys(
        x,
        ["copies", "agreement", "concurrency", "max_cc", "budget_cc", "rounds"],
        ["distinct", "review", "prompt", "placement", "preparation"],
    )
    n = bounded(x["copies"], 32)
    bounded(x["agreement"], n)
    bounded(x["concurrency"], 32)
    bounded(x["rounds"], 5)
    bounded(x["max_cc"], 2400000, 0)
    bounded(x["budget_cc"], 10**9, 0)
    if any(type(x.get(k, False)) is not bool for k in ("review", "distinct")):
        raise ValueError("Invalid execution flag")
    if (
        x.get("prompt", "plain") not in ("plain", "precise")
        or x.get("placement", "rotate") not in ("rotate", "local")
        or x.get("preparation", "cold") not in ("cold", "reuse", "required")
    ):
        raise ValueError("Invalid strategy")
    keys(recipe["recovery"], [], RECOVERY)
    if any(RECOVERY[k] != v for k, v in recipe["recovery"].items()):
        raise ValueError("Unexpected recovery")
    stages = recipe["stages"]
    if not isinstance(stages, list) or not 1 <= len(stages) <= 12:
        raise ValueError("Require 1 to 12 stages")
    for index, s in enumerate(stages):
        keys(s, ["template", "gates"], ["instruction"])
        if s["template"] not in TEMPLATES or not isinstance(
            s.get("instruction", ""), str
        ):
            raise ValueError("Invalid stage")
        checks = s["gates"]
        keys(checks, [], CHECKS)
        if "schema" in checks:
            check_shape(checks["schema"])
        for gate, arg in checks.items():
            if gate not in ("schema", "exact") and arg is not True:
                raise ValueError("Expected enabled gate")
        if "prior" in checks and not index:
            raise ValueError("No preceding stage")
        if s["template"] in ("implement", "test", "revise") and "code" not in checks:
            raise ValueError("Code requires the isolated project gate")
        for gate, required in dict(
            citation={"source", "key"},
            sum={"a", "b"},
            compare={"left", "right"},
            defect={"source"},
            content={"sha256"},
            file={"path", "sha256"},
            pixel={"image"},
        ).items():
            if gate in checks and not required <= set(contract.get("required", [])):
                raise ValueError("Missing gate inputs")
    if len(canonical(recipe).encode()) > 32768:
        raise ValueError("Recipe too large")
    return recipe["id"] + "@" + str(recipe["version"])


def builtins():
    return strict_json((ROOT / "recipes.json").read_text())


class Registry:
    def __init__(self, recipes=None):
        self.items = {}
        for recipe in builtins() if recipes is None else recipes:
            key = validate(recipe)
            if key in self.items:
                raise ValueError("Versions are immutable")
            self.items[key] = strict_json(canonical(recipe))

    def select(self, category, inputs, inventory, *, explicit=None, releases=None):
        name(category)
        if not isinstance(inputs, dict) or len(canonical(inputs).encode()) > 262144:
            raise ValueError("Expected bounded JSON object")
        if len({w.id for w in inventory}) != len(inventory):
            raise ValueError("Duplicate worker")
        options = []
        for key, d in sorted(self.items.items()):
            reasons = []
            x = d["execution"]
            if explicit and key != explicit:
                reasons.append("different version requested")
            if releases is not None and releases.get(key) != digest(d):
                reasons.append("outside release channel")
            if category != d["category"]:
                reasons.append("category")
            if not shaped(inputs, d["input"]):
                reasons.append("input schema")
            if any(
                k not in inputs or canonical(inputs[k]) != canonical(v)
                for k, v in d.get("when", {}).items()
            ):
                reasons.append("input predicate")
            workers = []
            excluded = {}
            for w in sorted(inventory, key=lambda w: w.id):
                why = []
                if not w.slots:
                    why.append("no slots")
                if not w.handles("answer", d.get("resources", {})):
                    why.append("resources or capability")
                if x.get("preparation") == "required" and "parent" not in w.checkpoints:
                    why.append("missing checkpoint")
                if why:
                    excluded[w.id] = why
                else:
                    workers.append(w.id)
            if len(workers) < (x["copies"] if x.get("distinct") else 1):
                reasons.append("insufficient workers")
            options.append(
                dict(
                    key=key,
                    digest=digest(d),
                    priority=d.get("priority", 0),
                    workers=workers,
                    excluded=excluded,
                    reasons=reasons,
                )
            )
        matches = [o for o in options if not o["reasons"]]
        choices = [
            o for o in matches if o["priority"] == max(m["priority"] for m in matches)
        ]
        selected = choices[0] if len(choices) == 1 else None
        return dict(
            category=category,
            explicit=explicit,
            inputs=digest(inputs),
            releases=releases,
            options=options,
            choices=[o["key"] for o in choices],
            decision="selected" if selected else "human" if choices else "ineligible",
            selected=selected,
        )
