"""Opt-in migration of the project-home controller. The team journal still owns external jobs."""

import fleet
import team_engine as team
import team_exchange
import team_store as db
from qtree_flow import Action, Engine, Journal, Output, Unconfirmed, Worker
from qtree_flow.policies import digest


def template(count, mode, helpers, serial, strict=False):
    def step(use, **kw):
        return dict(op="task", id=use, use=use, **kw)

    steps = [
        step("context"),
        dict(op="checkpoint", name="parent"),
        step("prepare"),
        step("instructions"),
        dict(
            op="fanout",
            id="checks",
            count=count,
            accept="all",
            outstanding="drain",
            body=step("reader", input={"$": "item"}, validate="nonempty"),
        ),
        dict(op="fanin", id="answers"),
    ]
    if helpers:
        steps.append(
            dict(
                op="map",
                id="helpers",
                items=helpers,
                body=step("delegate", validate="nonempty"),
            )
        )
    steps.append(
        step(
            "review",
            input={
                "checks": {"$": "steps.answers.value"},
                "helpers": {"$": "steps.helpers.value"} if helpers else [],
            },
        )
    )
    steps.append(
        step(
            "evidence" if mode == "read" else "integrate",
            validate=("evidence" if strict else "nonempty")
            if mode == "read"
            else {"and": ["tests", "evidence"]},
        )
    )
    return dict(
        schema=1,
        name="investigation" if mode == "read" else "tested-changes",
        version=2 if strict else 1,
        limit=1 if serial else 4,
        root=dict(op="sequence", steps=steps),
    )


def approval(count, mode, helpers, serial, strict=False):
    definition = template(count, mode, helpers, serial, strict)
    return dict(
        workflow=1, serial=serial, template=digest(definition), strict_evidence=strict
    )


def identity(rid):
    return "wf-" + digest(["project", rid])[:24]


def related(parent, aid, op):
    return {
        k: j
        for k, j in db.read(parent)["work"]["steps"].items()
        if j.get("flow_attempt") == aid or (op == "integrate" and j["kind"] == "writer")
    }


def confirmed_failure(jobs):
    return any(j["state"] == "failed" for j in jobs.values()) and all(
        j["state"] in ("done", "failed") and "cc" in j and not j.get("unconfirmed")
        for j in jobs.values()
    )


def receipt(aid, jobs):
    return dict(
        id=aid,
        cc=sum(j.get("cc", 0) for j in jobs.values()),
        jobs={
            k: {
                field: value
                for field, value in j.items()
                if field not in ("answer", "question", "error")
            }
            for k, j in jobs.items()
        },
    )


def reconcile_failed(parent):
    """Read-only external reconciliation. Never resubmit work for a closed parent."""
    row = db.read(parent)
    if row["state"] not in ("failed", "cancelled") or not row["spec"].get("workflow"):
        raise ValueError("Expected a closed workflow parent")
    rid = identity(parent)
    with Journal(db.ROOT / "workflows") as j:
        r = j.run(rid)
        if r["parent"] != parent or r["scope"]["context"]["approval"] != row["proof"]:
            raise ValueError("Parent approval mismatch")
        if r["state"] in ("failed", "cancelled"):
            return r
        pending = j.unsettled(rid)
        receipts = []
        for a in pending:
            jobs = related(parent, a["id"], a["action"])
            if not all(
                j.get("state") in ("done", "failed")
                and not j.get("unconfirmed")
                and ("cc" in j or j.get("kind") == "openai")
                for j in jobs.values()
            ):
                raise ValueError("External outcome not confirmed")
            if a["action"] == "integrate" and not confirmed_failure(jobs):
                raise ValueError("Check the state of writer commits and publication")
            receipts.append(receipt(a["id"], jobs))
        if r["charged"] + sum(x["cc"] for x in receipts) != row["cc"]:
            raise ValueError("Receipt amounts differ")
        if r["state"] == "paused":
            j.control(rid, "resume")
        with j.claim(rid) as owner:
            for a, paid in zip(pending, receipts):
                j.adopt(a, owner)
                from qtree_flow.steps import record

                out = record(
                    None,
                    row["state"],
                    receipt=paid,
                    worker=a["worker"],
                    attempt=a["id"],
                )
                j.settle(a, owner, out)
                j.finish_node(rid, a["path"], out)
            j.state(rid, owner, row["state"], reason="Confirmed failure in " + parent)
        return j.run(rid)


class Project:
    def __init__(self, run):
        self.run = run
        self.errors = []
        self.s = run.s
        self.definition = template(
            self.s["checks"],
            self.s["mode"],
            self.s["helpers"],
            self.s["serial"],
            self.s.get("strict_evidence", False),
        )
        if self.s["template"] != digest(self.definition) or self.s["workflow"] != 1:
            raise team.ScopeChanged("Workflow version changed. Preview again.")
        if run.w.get("context"):
            run.parent, run.anchor = run.w["context"]

    def pool(self):
        yield Worker("project-home", 4, db.HOME, capabilities=("project",))
        for target, entry in self.s["workers"].items():
            yield Worker(
                target,
                entry["slots"],
                entry["host"],
                "cpu",
                target,
                ("reader",),
                price=self.s["prices"][target],
            )

    def adapter(self, op):
        async def execute(call, data):
            token = team.FLOW_ATTEMPT.set(call.id)
            try:
                call.mark(team=self.run.rid, stage=op)
                answer, info = await self.perform(call, op, data)
                jobs = related(self.run.rid, call.id, op)
                return Output(answer, receipt(call.id, jobs), info)
            except Exception as error:
                self.errors.append(error)
                jobs = related(self.run.rid, call.id, op)
                if confirmed_failure(jobs):
                    return Output(
                        receipt=receipt(call.id, jobs),
                        success=False,
                        info={"failure": type(error).__name__},
                    )
                raise Unconfirmed() from error
            finally:
                team.FLOW_ATTEMPT.reset(token)

        # The legacy approval is rate-based. Only WebOS holds funds and signed
        # receipts, not a speculative local reservation, determine the cost.
        return Action(
            execute,
            "reader" if op == "reader" else "project",
            recover=execute,
            external_billing=True,
            description="Approved project operation " + op,
        )

    async def perform(self, call, op, data):
        r = self.run
        r.check()
        if op == "context":
            return await r.context(), {}
        if op == "prepare":
            await r.preparation()
            return r.w["prepared"], {}
        if op == "instructions":
            roles, checks = await r.instructions()
            r.w["instructions"] = dict(roles=roles, checks=checks)
            r.save()
            return r.w["instructions"], {}
        if op == "reader":
            role = r.w["instructions"]["roles"][data]
            check = r.w["instructions"]["checks"][data]
            target = call.worker.id
            if (
                target not in r.w["prepared"]
                or target not in r.available
                and role not in r.steps
            ):
                raise team.ScopeChanged("Reader unavailable. Check the approved scope.")
            r.w.setdefault("assign", {})[role] = target
            r.save()
            text = await r.worker(role, role, target, r.prompt(check))
            return text, dict(evidence=[r.steps[role]["job"]], verified=True)
        if op == "delegate":
            return await r.delegate(data), {}
        if op == "review":
            if not r.w.get("answer"):
                await r.review(
                    r.w["instructions"]["roles"], data["checks"] + data["helpers"]
                )
            return r.w["answer"], dict(model=True)
        await r.accept()
        if op == "integrate":
            delivery = r.w["delivery"]
            return delivery, dict(
                tests=delivery["checks"] == "passed",
                verified=r.w["verified"],
                evidence=[delivery["commit"]],
            )
        return r.w["answer"], dict(
            verified=r.w.get("verified", False),
            evidence=r.w.get("claims", []),
            unresolved=r.w.get("unresolved", []),
        )

    async def execute(self):
        r = self.run
        actions = {
            key: self.adapter(key)
            for key in (
                "context",
                "prepare",
                "instructions",
                "reader",
                "delegate",
                "review",
                "evidence",
                "integrate",
            )
        }
        with Engine(db.ROOT / "workflows", workers=self.pool(), actions=actions) as e:
            rid = identity(r.rid)
            row = e.preview(
                self.definition,
                rid=rid,
                project=self.s.get("project"),
                parent=r.rid,
                context={"approval": db.digest(self.s), "home": db.HOME},
            )
            r.w["workflow_id"] = rid
            r.save()
            if row["state"] == "preview":
                e.approve(rid, row["proof"])
            if row["state"] == "paused":
                e.control(rid, "resume")
            for target in self.s["workers"]:
                e.j.capacity(target, r.available.get(target, {}).get("slots", 0))
            result = await e.run(rid)
            if self.errors:
                deferred = (team.Pending, fleet.ReceiptPending, team_exchange.Waiting)
                raise next(
                    (x for x in self.errors if not isinstance(x, deferred)),
                    self.errors[0],
                )
            if result["state"] == "failed" and r.w.get("unresolved"):
                raise ValueError("Evidence incomplete. Review unresolved claims.")
            if result["state"] != "completed":
                raise team.ScopeChanged(
                    "Inspect workflow " + rid + " before continuing"
                )
            if db.read(r.rid)["cc"] != result["charged"]:
                raise team.ScopeChanged(
                    "Workflow and team receipts differ. Check both before continuing."
                )


async def execute(run):
    await Project(run).execute()
