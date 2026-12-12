"""Operator-only release ledger. No release mutation is exposed to an enrolled client."""

import time

from qtree_flow import Corrupt, Journal, webos
from qtree_flow.audit import audit
from qtree_flow.policies import canonical, digest

from .bench import benchmark, dataset
from .core import VERSION, selected_recipe
from .registry import ABI, ROOT, keys, strict_json, validate
from .replay import replay

STATES = (
    "draft",
    "validated",
    "simulated",
    "benchmarked",
    "live-tested",
    "qualified",
    "approved",
    "production",
    "deprecated",
)
MATRIX = [
    "cpu",
    "gpu",
    "multiple-cpu",
    "multiple-gpu",
    "mixed",
    "multi-host",
    "recovery",
]
MINIMUM = {"correctness": 1, "evidence_coverage": 1, "recovery_success": 1}
MAXIMUM = {"false_acceptance": 0, "false_rejection": 0}


def policy(required=None):
    return dict(
        require=MATRIX if required is None else required,
        minimum=MINIMUM.copy(),
        maximum=MAXIMUM.copy(),
    )


def check_policy(p):
    keys(p, ["require", "minimum", "maximum"])
    if (
        not isinstance(p["require"], list)
        or not p["require"]
        or set(p["require"]) - set(MATRIX)
    ):
        raise ValueError("Specify live hardware requirements")
    for field, defaults in (("minimum", MINIMUM), ("maximum", MAXIMUM)):
        keys(
            p[field],
            defaults,
            ["execution_ms", "cc", "completion", "human_frequency", "retry_frequency"],
        )
        if any(type(v) not in (int, float) or v < 0 for v in p[field].values()):
            raise ValueError("Expected numeric thresholds")
    if p["maximum"]["false_acceptance"] != 0:
        raise ValueError("False acceptance blocks promotion")


def check_metrics(metrics, p, baseline=None):
    for field, test in (
        ("minimum", lambda x, y: x >= y),
        ("maximum", lambda x, y: x <= y),
    ):
        for key, bound in p[field].items():
            observed = metrics.get(key)
            if observed is None or not test(observed, bound):
                raise ValueError("Qualification threshold failed: " + key)
            if baseline is not None and not test(observed, baseline[key]):
                raise ValueError("Regression: " + key)


def live_evidence(j, rid, recipe, usage):
    row = j.inspect(rid)
    ctx = row["scope"]["context"]
    if (
        ctx["backend"] != "webos"
        or ctx["harness"] != VERSION
        or digest(selected_recipe(ctx)) != digest(recipe)
    ):
        raise ValueError("Live proof must use the exact version")
    if replay(j, rid)["status"] != "verified":
        raise ValueError("Live validation failed")
    calls = [a for a in row["attempts"] if a["action"] == "generate"]
    bill = audit(j, rid, usage=usage)
    if bill["matched_turns"] != len(calls) or not calls or row["reserved"]:
        raise ValueError("Every live attempt requires a matched receipt")
    pool = {w["id"]: w for w in row["scope"]["workers"]}
    used = {a["worker"] for a in calls}
    processors = {pool[k]["processor"] for k in used}
    modes = [
        "mixed"
        if len(processors) > 1
        else ("multiple-" if len(used) > 1 else "") + next(iter(processors))
    ]
    if len({pool[k]["host"] for k in used}) > 1:
        modes.append("multi-host")
    if any(e["event"] == "recover" for e in row["events"]):
        modes.append("recovery")
    return dict(
        proof=digest([row["proof"], [a["result"]["receipt"] for a in calls]]),
        inputs=digest(row["inputs"]),
        modes=modes,
        workers=sorted(used),
        calls=len(calls),
        cc=row["charged"],
        elapsed_ms=round(1000 * (row["updated"] - row["started"])),
        reused_tokens=sum(
            sum(
                a["result"]["receipt"].get(k, 0)
                for k in ("local_disk", "host_ram", "resident")
            )
            for a in calls
        ),
    )


def qualify(evidence, previous=None):
    p = evidence["policy"]
    check_policy(p)
    if previous and not set(previous["policy"]["require"]) <= set(p["require"]):
        raise ValueError("A new version cannot silently drop hardware coverage")
    if not set(p["require"]) <= set().union(*(x["modes"] for x in evidence["live"])):
        raise ValueError("Missing live hardware proof")
    for split in ("development", "qualification"):
        report = evidence[split]
        if (
            report["dataset"] != digest(dataset(split))
            or report["definition"] != evidence["definition"]
        ):
            raise ValueError("Wrong dataset or definition")
        baseline = previous[split]["metrics"] if previous else None
        if report["metrics"]["wrong_verified"]:
            raise ValueError("Incorrect verified answer")
        check_metrics(report["metrics"], p, baseline)
        if previous:
            check_metrics(report["metrics"], previous["policy"], baseline)


class Releases:
    def __init__(self, directory):
        self.directory = directory
        with Journal(directory) as j:
            j.db.execute("""CREATE TABLE IF NOT EXISTS harness_history
                (seq INTEGER PRIMARY KEY, name TEXT, version TEXT, state TEXT,
                 at REAL, body TEXT, checksum TEXT UNIQUE)""")

    def history(self):
        events = []
        with Journal(self.directory) as j:
            for r in j.db.execute("SELECT * FROM harness_history ORDER BY seq"):
                body = strict_json(r["body"])
                event = dict(
                    key=r["version"],
                    name=r["name"],
                    state=r["state"],
                    at=r["at"],
                    body=body,
                )
                if (
                    digest([events[-1]["proof"] if events else None, event])
                    != r["checksum"]
                ):
                    raise Corrupt("Release history changed")
                events.append(dict(event, proof=r["checksum"]))
        return events

    def _append(self, history, recipe, state, body):
        key = validate(recipe)
        prev = history[-1]["proof"] if history else None
        now = time.time()
        checksum = digest(
            [prev, dict(key=key, name=recipe["id"], state=state, at=now, body=body)]
        )
        with Journal(self.directory) as j, j.tx():
            last = j.db.execute(
                "SELECT checksum FROM harness_history ORDER BY seq DESC LIMIT 1"
            ).fetchone()
            if (last[0] if last else None) != prev:
                raise ValueError("Release history changed. Refresh before proceeding")
            j.db.execute(
                "INSERT INTO harness_history(name,version,state,at,body,checksum) VALUES(?,?,?,?,?,?)",
                (recipe["id"], key, state, now, canonical(body), checksum),
            )
        return checksum

    def draft(self, recipe, requirements=None):
        key = validate(recipe)
        history = self.history()
        if any(e["key"] == key for e in history):
            raise ValueError("Choose a new version")
        p = policy() if requirements is None else requirements
        check_policy(p)
        return self._append(
            history,
            recipe,
            "draft",
            dict(recipe=recipe, policy=p, definition=digest(recipe), abi=ABI),
        )

    async def advance(self, key, *, runs=(), approve=None):
        history = self.history()
        e = latest(history).get(key)
        if not e or e["state"] in ("production", "deprecated"):
            raise ValueError("No pending release")
        state = STATES[STATES.index(e["state"]) + 1]
        body = e["body"]
        recipe = body["recipe"]
        if state == "validated":
            from qtree_flow.spec import document

            from .core import compile_flow

            document(compile_flow(recipe, ["reference"]))
        if state in ("simulated", "benchmarked"):
            split = "development" if state == "simulated" else "qualification"
            report = await benchmark(split, recipe=recipe)
            check_metrics(report["metrics"], body["policy"])
            body[split] = dict(
                dataset=report["dataset"],
                definition=report["definition"],
                metrics=report["metrics"],
                traces=digest(report["cases"]),
            )
        if state == "live-tested":
            if not runs:
                raise ValueError("Provide completed live run journals")
            usage = webos.launcher().turn_usage
            body["live"] = []
            body["limitations"] = recipe.get(
                "limitations", "Only tested worker groups and published fixture cases"
            )
            for directory, rid in runs:
                with Journal(directory) as j:
                    body["live"].append(live_evidence(j, rid, recipe, usage))
            if len({v["proof"] for v in body["live"]}) != len(runs):
                raise ValueError("Repeated evidence")
            qualify(body)
        if state in ("qualified", "approved", "production"):
            prev = next(
                (
                    v["body"]
                    for v in reversed(history)
                    if v["name"] == e["name"]
                    and v["key"] != key
                    and v["state"] in ("qualified", "production")
                ),
                None,
            )
            if prev is None:
                for path in ROOT.glob("qualified-*.json"):
                    saved = strict_json(path.read_text())["evidence"]
                    if (
                        saved["recipe"]["id"] == recipe["id"]
                        and saved["recipe"]["version"] < recipe["version"]
                    ):
                        qualify(body, saved)
            qualify(body, prev)
        if state in ("approved", "production") and approve != e["proof"]:
            raise ValueError(
                "Explicit operator confirmation of the release digest is required"
            )
        return self._append(history, recipe, state, body)

    def change(self, key, op, proof):
        history = self.history()
        e = latest(history)[key]
        if history[-1]["proof"] != proof:
            raise ValueError("Review the latest history first")
        if op == "rollback":
            if e["state"] != "production" or key in channel(history, "production"):
                raise ValueError(
                    "Only previously active, non-deprecated versions are rollback targets"
                )
            qualify(e["body"])
            state = "production"
        elif op == "deprecate" and e["state"] != "deprecated":
            state = "deprecated"
        else:
            raise ValueError("Unknown change")
        return self._append(
            history, e["body"]["recipe"], state, dict(e["body"], change=op)
        )

    def export(self, key):
        e = latest(self.history())[key]
        if e["state"] not in ("qualified", "approved", "production"):
            raise ValueError("Unqualified release")
        qualify(e["body"])
        return dict(key=key, evidence=e["body"], digest=digest(e["body"]))


def latest(history):
    return {e["key"]: e for e in history}


def channel(history, kind):
    by_key = latest(history)
    if kind == "qualified":
        return {
            k: e["body"]["definition"]
            for k, e in by_key.items()
            if e["state"] in ("qualified", "approved", "production")
        }
    if kind != "production":
        raise ValueError("Invalid release channel")
    active = {e["name"]: e for e in history if e["state"] == "production"}
    return {
        e["key"]: e["body"]["definition"]
        for e in active.values()
        if by_key[e["key"]]["state"] != "deprecated"
    }


def shipped():
    # Operator-installed evidence is part of the release, never a client parameter.
    result = {}
    for file in ROOT.glob("qualified-*.json"):
        item = strict_json(file.read_text())
        body = item["evidence"]
        if (
            digest(body) != item["digest"]
            or digest(body["recipe"]) != body["definition"]
            or validate(body["recipe"]) != item["key"]
            or body["abi"] != ABI
        ):
            raise Corrupt("Invalid qualification record")
        qualify(body)
        result[item["key"]] = body["definition"]
    return result
