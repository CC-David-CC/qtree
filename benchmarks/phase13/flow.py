"""The controller owns transitions, source selection limits, tests, cost and delivery."""

from qtree_code import index
from qtree_flow import Action, Engine, Worker
from qtree_harness.core import match, ref
from team_git import git

from . import fixture as f
from . import tasks

LEVELS = (4, 3, 2)
LIMIT = 12000
BUDGET = 6 * LIMIT
PROJECT = "historical"
STAGES = ("investigate", "diagnose", "implement")


def definition():
    steps = [dict(op="task", use="open", id="start", max_cc=0, input={})]
    prior = "start"
    for stage in STAGES:

        def exchange(stage=stage, prior=prior):
            return dict(
                op="sequence",
                steps=[
                    dict(
                        op="task",
                        use="generate",
                        max_cc=LIMIT,
                        input=dict(prompt=ref("prev.prompt"), max_tokens=512),
                    ),
                    dict(
                        op="task",
                        use=stage,
                        max_cc=0,
                        input=dict(
                            packet=ref("steps." + prior + ".value"), reply=ref("prev")
                        ),
                    ),
                ],
            )

        steps.append(exchange())
        steps.append(
            {
                "id": stage,
                "op": "branch",
                "if": match("prev.status", "invalid"),
                "then": exchange(),
                "else": dict(op="value", value=ref("prev")),
            }
        )
        steps.append(
            {
                "op": "branch",
                "if": match("prev.status", "continue"),
                "then": dict(op="value", value=ref("prev")),
                "else": dict(op="terminate", value=ref("prev")),
            }
        )
        prior = stage
    steps.append(dict(op="task", use="verify", input=ref("prev"), max_cc=0))
    steps.append(
        {
            "op": "branch",
            "if": match("prev.status", "candidate"),
            "then": dict(op="task", use="assess", input=ref("prev"), max_cc=0),
            "else": dict(op="value", value=ref("prev")),
        }
    )
    return dict(
        schema=1,
        name="blind-repair",
        version=1,
        limit=1,
        budget_cc=BUDGET,
        root=dict(op="sequence", steps=steps),
    )


class Trial:
    def __init__(self, repo, level):
        if level not in LEVELS:
            raise ValueError("Invalid level")
        self.repo, self.level = repo, level
        self.files = f.snapshot(repo)
        self.scoped = f.visible_files(self.files)

    def open(self, call, data):
        if (
            git(self.repo, "rev-parse", "HEAD") != f.BASE
            or git(self.repo, "rev-list", "--all", "--count") != "1"
        ):
            raise ValueError("Fresh pinned replay required")
        m = index.build(
            PROJECT,
            self.repo,
            f.BASE,
            sorted(self.scoped),
            history=False,
            semantic=False,
        )
        results = tasks.search(PROJECT, m, tasks.COMPLAINT)
        baseline = f.regress(self.files)
        visible = f.probe(self.files, "visible")
        hidden = f.probe(self.files, "hidden")
        controls = f.probe(self.files, "audit")
        if not (
            baseline["passed"]
            and f.red(visible)
            and f.red(hidden[:3])
            and f.green(hidden[3:])
            and f.red(controls[:3])
            and f.green(controls[3:])
        ):
            raise ValueError("Baseline failed to reproduce cleanly")
        return dict(
            prompt=tasks.investigation(self.level, results),
            token=m["id"],
            baseline=baseline,
            visible=visible,
            hidden=hidden,
            controls=controls,
        )

    def parse(self, stage):
        def check(call, data):
            packet = data["packet"]
            try:
                answer = tasks.decode(data["reply"])
                return getattr(self, stage)(packet, answer)
            except (ValueError, SyntaxError, RecursionError, OverflowError):
                # Fixed retry message. Never send a hidden failure or a suggested location back.
                return dict(
                    status="invalid",
                    stage=stage,
                    prompt=packet["prompt"]
                    + "\nThe response did not satisfy the requested format or scope. Check every field and return only valid JSON.",
                )

        return check

    def investigate(self, packet, answer):
        symbol, sample = tasks.select(
            index.read(PROJECT, packet["token"]), self.level, answer
        )
        listing = tasks.source(symbol, self.scoped)
        answer = dict(answer, sample=sample)
        observed = f.probe(self.files, "visible", sample)
        if not f.red(observed):
            return dict(status="unreproduced", stage="investigate")
        return dict(
            status="continue",
            symbol=symbol,
            sample=sample,
            choice=answer,
            observed=observed,
            prompt=tasks.diagnosis(self.level, answer, observed, listing),
        )

    def diagnose(self, packet, answer):
        symbol = packet["symbol"]
        tasks.plan(symbol, answer, self.scoped)
        if answer["dependencies"]:
            return dict(status="outside_scope", stage="diagnose")
        return dict(
            status="continue",
            symbol=symbol,
            sample=packet["sample"],
            plan=answer,
            prompt=tasks.implementation(
                self.level, symbol, answer, tasks.source(symbol, self.scoped)
            ),
        )

    def implement(self, packet, answer):
        symbol = packet["symbol"]
        path = symbol["path"]
        text = tasks.edit(self.scoped[path], symbol, answer)
        return dict(status="continue", path=path, text=text, sample=packet["sample"])

    def verify(self, call, packet):
        path, text = packet["path"], packet["text"]
        files = self.files | {path: text}
        suite = f.regress(files)
        visible = f.probe(files, "visible", packet["sample"])
        hidden = f.probe(files, "hidden")
        evidence = dict(suite=suite, visible=visible, hidden=hidden)
        if not (suite["passed"] and f.green(visible + hidden)):
            return dict(status="rejected", stage="verify", **evidence)
        sha = f.commit(self.repo, path, text)
        return dict(status="candidate", commit=sha, **evidence)

    def assess(self, call, packet):
        sha = packet["commit"]
        files = f.snapshot(self.repo, sha)
        # A second device, payload, failure position and control, after the proposed acceptance.
        controls = f.probe(files, "audit")
        verdict = dict(packet, stage="assess", controls=controls)
        if not f.green(controls):
            return dict(verdict, status="false_accept")
        f.deliver(self.repo, sha)
        return dict(verdict, status="verified", branch=f.BRANCH)

    def engine(self, directory, worker, generate, version):
        actions = {
            stage: Action(self.parse(stage), repeatable=True, version=version)
            for stage in STAGES
        }
        for name in ("open", "verify", "assess"):
            actions[name] = Action(
                getattr(self, name), repeatable=True, version=version
            )
        return Engine(
            directory,
            workers=[Worker("controller"), worker],
            actions={**actions, "generate": generate},
        )
