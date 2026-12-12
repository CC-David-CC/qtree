"""Compile typed requests to ordinary qtree v1 machines. No dynamic operations."""

from qtree_flow import Action, Engine, Journal, Worker
from qtree_flow.policies import canonical, digest

from .gates import judge
from .registry import Registry, strict_json, validate
from .workers import python_action

CONTROL = Worker("harness-control", 32, capabilities=("judge",))
VERSION = "harness-v1"


def ref(path):
    return {"$": path}


def match(path, value):
    return {"eq": [ref(path), value]}


def transition(recipe, verdict, index, workers):
    """Reference rule used by replay as well as the state table compiler."""
    if verdict["status"] == "verified":
        return "$done"
    if verdict["reason"] == "budget":
        return "budget"
    x = recipe["execution"]
    if (
        index + 1 < x["rounds"]
        and verdict["reason"] in recipe["recovery"]
        and (
            verdict["reason"] != "conflict" or len(workers) > x["copies"] * (index + 1)
        )
    ):
        return "r" + str(index + 1)
    return "review" if x.get("review") else "$failed"


def stop(key, message):
    return dict(
        do=dict(
            op="sequence",
            steps=[
                dict(op="value", id="finding", value=ref("prev")),
                dict(op="pause", name=key, message=message),
                dict(op="terminate", state="failed", value=ref("steps.finding.value")),
            ],
        )
    )


def assignment(recipe, workers, round_index, copy):
    n = recipe["execution"]["copies"]
    offset = round_index * n if len(workers) > n else round_index
    return workers[(offset + copy) % len(workers)]


def compile_flow(recipe, workers):
    validate(recipe)
    x = recipe["execution"]
    steps = []
    for index, stage in enumerate(recipe["stages"]):
        prefix = "stage" + str(index)
        prior = ref("steps.stage" + str(index - 1) + ".value.value") if index else None
        states = {
            "review": stop(
                prefix + "Review",
                "No verified result. Inspect evidence. Acknowledge to close without acceptance.",
            ),
            "budget": stop(
                prefix + "Budget",
                "Budget exhausted. Close this run and approve a new preview to spend more.",
            ),
        }
        for round_index in range(x["rounds"]):
            candidates = []
            for i in range(x["copies"]):
                worker = assignment(recipe, workers, round_index, i)
                inputs = dict(
                    stage=stage["template"],
                    index=index,
                    round=round_index,
                    copy=i,
                    inputs=ref("params.payload"),
                    prior=prior,
                    instruction={"literal": stage.get("instruction", "")},
                    preparation=x.get("preparation", "cold"),
                    prompt=x.get("prompt", "plain"),
                    strategy=ref("prev.reason") if round_index else "initial",
                )
                candidates.append(
                    dict(
                        op="task",
                        id=f"answer{i}",
                        use="generate",
                        input=inputs,
                        max_cc=x["max_cc"],
                        wait_for_slot=10,
                        resources={**recipe.get("resources", {}), "workers": [worker]},
                    )
                )
            fan = dict(
                op="parallel",
                id="answers",
                steps=candidates,
                accept="gather",
                collect="records",
            )
            check = dict(
                op="task",
                use="judge",
                id="check",
                max_cc=0,
                input=dict(
                    stage={"literal": stage},
                    records=ref("prev"),
                    inputs=ref("params.payload"),
                    prior=prior,
                    agreement=x["agreement"],
                ),
            )
            rules = [{"if": match("prev.status", "verified"), "goto": "$done"}]
            for reason in ("budget", *sorted(recipe["recovery"])):
                target = transition(
                    recipe, dict(status="rejected", reason=reason), round_index, workers
                )
                rules.append({"if": match("prev.reason", reason), "goto": target})
            states[f"r{round_index}"] = dict(
                do=dict(op="sequence", steps=[fan, check]),
                rules=rules,
                on=dict(default="review" if x.get("review") else "$failed"),
            )
        steps.append(
            dict(
                op="machine", id=prefix, start="r0", max=x["rounds"] + 1, states=states
            )
        )
        if stage["gates"].get("human"):
            steps.append(
                dict(
                    op="approve",
                    name=prefix + "Approval",
                    message="Inspect the checked result and approve this stage.",
                )
            )
    return dict(
        schema=1,
        name=recipe["id"],
        version=recipe["version"],
        budget_cc=x["budget_cc"],
        limit=x["concurrency"],
        root=dict(op="sequence", steps=steps),
    )


def engine_config(workers, action):
    if action.external_billing or action.capability != "answer":
        raise ValueError("A bounded answer adapter is required")
    return dict(
        workers=[*workers, CONTROL],
        actions=dict(
            generate=action,
            judge=Action(
                lambda call, data: judge(data),
                "judge",
                repeatable=True,
                version=VERSION,
            ),
        ),
    )


def selected_recipe(context):
    return context["registry"][context["selection"]["selected"]["key"]]


def order(recipe, choice, pool):
    checkpoint = {w.id for w in pool if "parent" in w.checkpoints}
    ids = choice["workers"]
    if recipe["execution"].get("placement") == "local":
        return sorted(ids, key=lambda w: w not in checkpoint)
    return ids


class Harness:
    def __init__(
        self,
        directory,
        *,
        registry=None,
        workers=None,
        action=None,
        backend="python",
        releases=None,
        settings=None,
    ):
        self.registry = registry or Registry()
        self.workers = list(
            workers
            if workers is not None
            else [
                Worker("python", 4, processor="cpu", capabilities=("answer", "image"))
            ]
        )
        if any(w.id == CONTROL.id or "judge" in w.capabilities for w in self.workers):
            raise ValueError("Reserved controller capability")
        self.action = action or python_action()
        self.backend = backend
        self.settings = settings or {}
        self.releases = releases
        self.directory = directory

    def plan(
        self,
        category,
        inputs,
        *,
        explicit=None,
        project=None,
        service=False,
        rid=None,
        save=False,
    ):
        selection = self.registry.select(
            category, inputs, self.workers, explicit=explicit, releases=self.releases
        )
        context = strict_json(
            canonical(
                dict(
                    harness=VERSION,
                    backend=self.backend,
                    settings=self.settings,
                    selection=selection,
                    registry=self.registry.items,
                    service=int(service),
                )
            )
        )
        choice = selection["selected"]
        if not choice:
            # Preserve even unsuccessful decisions without creating runnable jobs.
            with Journal(self.directory) as j:
                record = dict(
                    context=context,
                    inputs=inputs,
                    inventory=[w.public() for w in self.workers],
                    project=project,
                )
                token = j.artifact(record)
            return dict(state=selection["decision"], selection=selection, record=token)
        recipe = selected_recipe(context)
        allowed = order(recipe, choice, self.workers)
        spec = compile_flow(recipe, allowed)
        if self.backend == "python" and self.action.version == "reference-1":
            spec["budget_cc"] = 0
        scope_workers = [w for w in self.workers if w.id in allowed]
        context.update(inventory=[w.public() for w in self.workers], order=allowed)
        with Engine(self.directory, **engine_config(scope_workers, self.action)) as e:
            plan = e.plan(spec, {"payload": inputs}, context=context)
            if save:
                return e.j.create(**plan, project=project, rid=rid)
            return plan

    def preview(self, *args, **kwargs):
        return self.plan(*args, **kwargs, save=True)

    def control(self, rid, op, **kw):
        with Journal(self.directory) as j:
            row = j.run(rid)
            if (row["scope"].get("context") or {}).get("harness") != VERSION:
                raise ValueError("Not a harness run")
            if op == "signal":
                check_signal(row, kw.get("key"), kw.get("value"))
            return j.control(rid, op, **kw)

    def approve(self, rid, proof):
        return self.control(rid, "approve", proof=proof)

    async def run(self, rid):
        with Engine(self.directory, **engine_config(self.workers, self.action)) as e:
            context = e.j.run(rid)["scope"]["context"]
            if (
                context.get("harness") != VERSION
                or self.backend != context["backend"]
                or digest(self.settings) != digest(context["settings"])
            ):
                raise ValueError("Use the approved backend")
            return await e.run(rid)

    def result(self, rid):
        with Journal(self.directory) as j:
            return summary(j, rid)


def check_signal(row, key, value):
    if (
        row["state"] != "paused"
        or row["reason"] != "signal:" + str(key)
        or type(value) is not bool
        or (not key.endswith("Approval") and not value)
    ):
        raise ValueError("Expected a current, explicit review decision")


def summary(j, rid):
    row = j.run(rid)
    ctx = row["scope"]["context"]
    if not ctx or ctx.get("harness") != VERSION:
        raise ValueError("Not a harness run")
    last = j.db.execute(
        """SELECT n.* FROM nodes n JOIN attempts a USING(rid,path)
           WHERE n.rid=? AND a.action='judge' AND n.record IS NOT NULL AND a.state='success'
           ORDER BY n.rowid DESC LIMIT 1""",
        (rid,),
    ).fetchone()
    finding = j.result(last)["value"] if last else None
    status = "inconclusive"
    if (
        row["state"] == "completed"
        and finding
        and finding["status"] == "verified"
        and not row["reserved"]
        and digest(row["result"]["value"]) == digest(finding)
    ):
        status = "verified"
    elif row["result"] and row["result"]["state"] == "denied":
        status = "rejected"
    elif finding and finding["status"] != "verified":
        status = finding["status"]
    return dict(
        rid=rid,
        workflow=ctx["selection"]["selected"]["key"],
        backend=ctx["backend"],
        state=row["state"],
        status=status,
        reason=row["reason"],
        value=finding["value"] if status == "verified" else None,
        finding=finding,
        charged=row["charged"],
        reserved=row["reserved"],
        budget=row["budget"],
    )
