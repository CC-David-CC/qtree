"""The v1 authoring format. Inputs are data, never interpreted as code."""

import json
import re
import tomllib
from pathlib import Path

from .policies import canonical, check_policy, check_validator, integer, number

NAME = re.compile(r"[A-Za-z][A-Za-z0-9_-]{0,79}")
RUN = re.compile(r"wf-[a-f0-9]{24}")
MAX_TASKS = 100000
MAX_DEPTH = 32
FANS = {"fanout", "map", "scatter", "broadcast", "partition", "foreach"}
JOINS = {"fanin", "gather", "join", "reduce", "merge", "barrier"}
SERIAL = {"sequence", "pipeline"}
COMMON = {
    "id",
    "role",
    "op",
    "validate",
    "budget_cc",
    "timeout",
    "weight",
    "needs",
    "when",
}
FAN_FIELDS = {"accept", "outstanding", "collect", "limit"}
OPS = {
    "task": {
        "use",
        "input",
        "retry",
        "backoff",
        "priority",
        "resources",
        "select",
        "count",
        "max_cc",
        "task_cc",
        "wait_for_slot",
        "reassign",
        *FAN_FIELDS,
    },
    "value": {"value"},
    "parallel": {"steps", *FAN_FIELDS},
    "race": {"steps", *FAN_FIELDS},
    "graph": {"steps", "return", *FAN_FIELDS},
    "workflow": {"name", "input", "depth"},
    "branch": {"if", "then", "else"},
    "condition": {"if", "then", "else"},
    "switch": {"on", "cases", "default"},
    "route": {"on", "cases", "default"},
    "loop": {"body", "max", "until", "input"},
    "until": {"body", "max", "until", "input"},
    "retry": {"body", "attempts", "backoff"},
    "fallback": {"body", "otherwise", "on"},
    "compensate": {"body", "undo"},
    "checkpoint": {"name", "value"},
    "snapshot": {"name", "value"},
    "restore": {"name"},
    "fork": {"name", "body"},
    "wait": {"signal", "seconds"},
    "signal": {"name", "value"},
    "pause": {"name", "message"},
    "approve": {"name", "message"},
    "terminate": {"state", "value"},
    "cancel": set(),
    "machine": {"start", "states", "max"},
    **{op: {"steps"} for op in SERIAL},
    **{op: {"items", "body", "parts", "count", *FAN_FIELDS} for op in FANS},
    **{op: {"from", "accept", "collect", "using", "input"} for op in JOINS},
}
OPS["broadcast"].add("input")
EXPECT = {
    "task": {"use"},
    "parallel": {"steps"},
    "race": {"steps"},
    "graph": {"steps"},
    "workflow": {"name"},
    "branch": {"if", "then"},
    "condition": {"if", "then"},
    "switch": {"on", "cases"},
    "route": {"on", "cases"},
    "loop": {"body", "max"},
    "until": {"body", "max", "until"},
    "retry": {"body", "attempts"},
    "fallback": {"body", "otherwise"},
    "compensate": {"body", "undo"},
    "checkpoint": {"name"},
    "snapshot": {"name"},
    "restore": {"name"},
    "fork": {"name", "body"},
    "signal": {"name"},
    "pause": {"name"},
    "approve": {"name"},
    "machine": {"start", "states", "max"},
    **{op: {"steps"} for op in SERIAL},
    **{op: {"body"} for op in FANS},
}
RESOURCE_FIELDS = {
    "processor",
    "model",
    "workers",
    "hosts",
    "avoid",
    "memory",
    "disk",
    "context",
    "local",
    "requires",
    "objective",
    "anti_affinity",
    "affinity",
    "distinct",
    "weights",
}
OBJECTIVES = {
    "economy",
    "latency",
    "throughput",
    "quality",
    "reliability",
    "locality",
    "balanced",
}
SELECT = {"one", "many", "all", "eligible", "weighted"}
EVENTS = {
    "success",
    "failed",
    "invalid",
    "partial",
    "conflict",
    "confidence",
    "budget",
    "timeout",
    "unavailable",
    "denied",
    "changed",
    "cancelled",
    "signalled",
    "fallback",
    "exhausted",
    "default",
}
END = {"$done", "$failed", "$cancel"}
COLLECT = {
    "values",
    "records",
    "first",
    "last",
    "sum",
    "count",
    "concat",
    "merge",
    "winner",
    "min",
    "max",
    "mean",
    "unique",
}


def load(path):
    path = Path(path)
    data = path.read_text()
    if path.suffix == ".toml":
        return tomllib.loads(data)
    if path.suffix in (".yaml", ".yml"):
        import yaml

        return yaml.safe_load(data)
    return json.loads(data)


def name(value):
    if not isinstance(value, str) or not NAME.fullmatch(value):
        raise ValueError("Expected a short identifier")
    return value


def lookup(root, path):
    for key in path.split("."):
        if isinstance(root, list) and key.isdecimal() and int(key) < len(root):
            root = root[int(key)]
        elif isinstance(root, dict) and key in root:
            root = root[key]
        else:
            raise ValueError("Unknown workflow input " + path)
    return root


def resolve(x, env):
    if isinstance(x, list):
        return [resolve(v, env) for v in x]
    if isinstance(x, dict):
        if x.keys() == {"$"}:
            return lookup(env, x["$"])
        if x.keys() == {"literal"}:
            return x["literal"]
        if x.keys() == {"text"} and isinstance(x["text"], list):
            return "".join(str(resolve(v, env)) for v in x["text"])
        return {k: resolve(v, env) for k, v in x.items()}
    return x


def predicate(expr, env):
    if type(expr) is bool:
        return expr
    if not isinstance(expr, dict) or len(expr) != 1:
        raise ValueError("Expected one condition")
    op, parts = next(iter(expr.items()))
    if op in ("and", "or"):
        if not isinstance(parts, list) or not parts:
            raise ValueError("Empty condition")
        return (all if op == "and" else any)(predicate(v, env) for v in parts)
    if op == "not":
        return not predicate(parts, env)
    if op == "truth":
        return bool(resolve(parts, env))
    if not isinstance(parts, list) or len(parts) != 2:
        raise ValueError("Expected two operands")
    a, b = resolve(parts, env)
    operations = {
        "eq": lambda: canonical(a) == canonical(b),
        "ne": lambda: canonical(a) != canonical(b),
        "lt": lambda: a < b,
        "gt": lambda: a > b,
        "ge": lambda: a >= b,
        "le": lambda: a <= b,
        "in": lambda: a in b,
    }
    if op not in operations:
        raise ValueError("Unknown condition " + op)
    return operations[op]()


def check_condition(expr):
    if type(expr) is bool:
        return
    if not isinstance(expr, dict) or len(expr) != 1:
        raise ValueError("Invalid predicate")
    op, args = next(iter(expr.items()))
    if op in ("and", "or"):
        if not isinstance(args, list) or not args:
            raise ValueError("Empty predicate")
        for item in args:
            check_condition(item)
    elif op == "not":
        check_condition(args)
    elif op != "truth" and (
        op not in ("eq", "ne", "lt", "gt", "le", "ge", "in")
        or not isinstance(args, list)
        or len(args) != 2
    ):
        raise ValueError("Unknown predicate or wrong operand count")


def document(spec):
    if not isinstance(spec, dict) or spec.keys() - {
        "schema",
        "name",
        "version",
        "root",
        "workflows",
        "params",
        "budget_cc",
        "timeout",
        "limit",
        "priority",
        "max_tasks",
        "description",
    }:
        raise ValueError("Unknown workflow fields")
    if type(spec.get("schema")) is not int or spec["schema"] != 1 or "root" not in spec:
        raise ValueError("A version 1 workflow requires a root")
    name(spec.get("name"))
    integer(spec.get("version"), positive=True)
    for k in ("budget_cc", "priority", "max_tasks", "limit"):
        if k in spec:
            integer(spec[k], positive=k in ("max_tasks", "limit"))
    if spec.get("max_tasks", 1) > MAX_TASKS:
        raise ValueError("Task bound too high")
    if "timeout" in spec:
        number(spec["timeout"], positive=True)
    if not isinstance(spec.get("params", {}), dict):
        raise ValueError("Parameters must be an object")
    if len(canonical(spec).encode()) > 8 * 1024 * 1024:
        raise ValueError("Workflow definition exceeds 8 MiB")
    templates = spec.get("workflows", {})
    if not isinstance(templates, dict):
        raise ValueError("Expected a workflow dictionary")
    uses = set()
    validators = set()

    def validation(rule):
        check_validator(rule)
        if isinstance(rule, dict):
            op, val = next(iter(rule.items()))
            if op == "custom":
                validators.add(name(val))
            elif op in ("and", "or"):
                for sub in val:
                    validation(sub)
            elif op == "not":
                validation(val)

    def check(node, depth=0, graph=False):
        if depth >= MAX_DEPTH:
            raise ValueError("Workflow nesting too deep")
        if not isinstance(node, dict) or node.get("op") not in OPS:
            raise ValueError("Unknown workflow operation")
        op = node["op"]
        if extra := node.keys() - OPS[op] - COMMON:
            raise ValueError(f"Unknown {op} fields {sorted(extra)}")
        if missing := EXPECT.get(op, set()) - node.keys():
            raise ValueError(f"Missing {op} fields {sorted(missing)}")
        for k in ("id", "name", "use", "role", "signal"):
            if k in node:
                name(node[k])
        for expr in ("when", "if", "until"):
            if expr in node:
                check_condition(node[expr])
        if "needs" in node:
            deps = node["needs"]
            if (
                not isinstance(deps, list)
                or not all(isinstance(x, str) for x in deps)
                or len(set(deps)) != len(deps)
            ):
                raise ValueError("Dependencies must be unique step IDs")
        if "needs" in node and not graph:
            raise ValueError("Explicit dependencies belong in graph steps")
        for k in (
            "limit",
            "max",
            "attempts",
            "budget_cc",
            "priority",
            "retry",
            "max_cc",
            "task_cc",
            "parts",
            "depth",
            "count",
        ):
            if k in node:
                integer(
                    node[k],
                    positive=k
                    not in ("budget_cc", "max_cc", "task_cc", "retry", "priority"),
                )
                if (
                    k in ("attempts", "count", "parts", "max", "retry")
                    and node[k] > MAX_TASKS
                ):
                    raise ValueError("Iteration bound too high")
        for k in ("weight", "timeout", "backoff", "seconds", "wait_for_slot"):
            if k in node:
                number(node[k], positive=k in ("weight", "timeout"))
        if "validate" in node:
            validation(node["validate"])
        if "accept" in node:
            check_policy(node["accept"])
        if node.get("collect", "values") not in COLLECT:
            raise ValueError("Unknown collection operation")
        if node.get("outstanding", "drain") not in ("cancel", "drain", "continue"):
            raise ValueError("Unknown outstanding-work policy")
        if op == "task":
            uses.add(node["use"])
            mode = node.get("select", "one")
            if mode not in SELECT or mode == "many" and "count" not in node:
                raise ValueError("Invalid selection or missing count")
            if "count" in node and mode not in ("many", "weighted"):
                raise ValueError("Use many or weighted for a selection count")
            if type(node.get("reassign", True)) is not bool:
                raise ValueError("reassign is Boolean")
            if mode == "one" and FAN_FIELDS & node.keys():
                raise ValueError("Selection policy requires multiple workers")
            resources = node.get("resources", {})
            if not isinstance(resources, dict) or resources.keys() - RESOURCE_FIELDS:
                raise ValueError("Unknown resource fields")
            if resources.get("objective", "balanced") not in OBJECTIVES:
                raise ValueError("Unknown scheduling objective")
            for field in ("workers", "hosts", "requires", "avoid"):
                if field in resources and (
                    not isinstance(resources[field], list)
                    or not all(isinstance(x, str) for x in resources[field])
                ):
                    raise ValueError("Resource filters require lists")
            for field in ("context", "memory", "disk"):
                if field in resources:
                    integer(resources[field])
            if type(resources.get("distinct", False)) is not bool or not isinstance(
                resources.get("weights", {}), dict
            ):
                raise ValueError("Invalid placement settings")
            for key, v in resources.get("weights", {}).items():
                if key not in OBJECTIVES - {"balanced"}:
                    raise ValueError("Invalid objective weight")
                number(v)
        if (
            op == "fallback"
            and "on" in node
            and (not isinstance(node["on"], list) or set(node["on"]) - EVENTS)
        ):
            raise ValueError("Invalid fallback events")
        if op == "workflow" and node["name"] not in templates:
            raise ValueError("Unknown workflow " + node["name"])
        if op in FANS and ("items" in node) == ("count" in node):
            raise ValueError("Choose either items or count")
        if op == "partition" and "parts" not in node:
            raise ValueError("Set the number of partitions")
        if op == "wait" and ("seconds" in node) == ("signal" in node):
            raise ValueError("Choose a wait time or one signal")
        if op == "terminate" and node.get("state", "success") not in (
            "success",
            "failed",
            "cancelled",
        ):
            raise ValueError("Unknown termination state")
        if op == "machine":
            states = node["states"]
            if not isinstance(states, dict) or node["start"] not in states:
                raise ValueError("Unknown initial state")
            for key, state in states.items():
                name(key)
                if state.keys() - {"do", "on", "rules"} or "do" not in state:
                    raise ValueError("Invalid state")
                check(state["do"], depth + 1)
                on = state.get("on", {})
                if on.keys() - EVENTS:
                    raise ValueError("Unknown event")
                targets = list(on.values())
                for rule in state.get("rules", []):
                    if rule.keys() != {"if", "goto"}:
                        raise ValueError("Invalid transition")
                    check_condition(rule["if"])
                    targets.append(rule["goto"])
                if any(t not in states and t not in END for t in targets):
                    raise ValueError("Unknown transition target")
        if "steps" in node:
            steps = node["steps"]
            if not isinstance(steps, list) or not steps:
                raise ValueError("Expected a nonempty step list")
            seen = set()
            for step in steps:
                check(step, depth + 1, op == "graph")
                if "id" in step:
                    if step["id"] in seen:
                        raise ValueError("Duplicate step")
                    seen.add(step["id"])
                elif op == "graph":
                    raise ValueError("Graph steps require IDs")
            if op == "graph":
                dependencies = {s["id"]: set(s.get("needs", [])) for s in steps}
                while dependencies:
                    ready = {k for k, ds in dependencies.items() if not ds}
                    if not ready:
                        raise ValueError(
                            "Missing or cyclic dependencies. Use a bounded machine for cycles"
                        )
                    dependencies = {
                        k: v - ready for k, v in dependencies.items() if k not in ready
                    }
                if node.get("return") and node["return"] not in seen:
                    raise ValueError("Unknown return step")
        if "cases" in node:
            if not isinstance(node["cases"], dict) or not node["cases"]:
                raise ValueError("Supply named cases")
            for step in node["cases"].values():
                check(step, depth + 1)
        for k in ("body", "then", "else", "otherwise", "default", "undo", "using"):
            if k in node:
                check(node[k], depth + 1)

    for key, sub in templates.items():
        name(key)
        check(sub)
    check(spec["root"])
    return uses, validators
