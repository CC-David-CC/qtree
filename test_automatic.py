"""End-to-end qualification of the automatic controller without a network."""

import asyncio
import json
import unittest
from unittest.mock import patch

import team_workflows as api
import test_assembly as fixtures
from qtree_code import service, work
from qtree_flow import Action, Worker
from team_git import git

check = fixtures.check


class Automatic(unittest.TestCase):
    execute = fixtures.Assembly.execute
    clean = fixtures.Assembly.clean

    def setUp(self):
        fixtures.Assembly.setUp(self)
        self.auto = dict(
            name="values",
            members={"lib": "lib", "app": "app"},
            terms=["value"],
            outcomes=[
                dict(
                    id="producer",
                    repo="lib",
                    description="Produce the value two",
                    checks=[check("import value;assert value.n==2")],
                ),
                dict(
                    id="consumer",
                    repo="app",
                    description="Display the value three",
                    checks=[check("import value;assert value.n==3")],
                ),
            ],
            checks=self.a["checks"],
        )
        self.app = dict(self.member, auto_for={"lib": dict(write=["value.py"])})
        self.owner = dict(
            read=["value.py"],
            checks=[check("import value")],
            automatic=self.auto,
            auto_for={"lib": dict(write=["value.py"])},
        )
        self.logs = []
        self.answers = []
        self.reply = dict(
            changes=[
                dict(file=1, covers=["consumer"], goal="Display three", after=[2]),
                dict(file=2, covers=["producer"], goal="Produce two"),
            ]
        )
        self.writer = None

        def respond(call, data):
            p = data["prompt"]
            self.logs.append(p)
            if "Assignment " in p:
                if self.writer:
                    return self.writer(p)
                return json.dumps(
                    dict(content="n = " + ("2" if "in lib/" in p else "3") + "\n")
                )
            return json.dumps(self.answers.pop(0) if self.answers else self.reply)

        self.backend = (
            [Worker("gpu" + str(i), capabilities=("webos",)) for i in [1, 2]],
            Action(respond, "webos", repeatable=True),
        )

    def plan(self, **params):
        work.register("app", self.app)
        work.register("lib", self.owner)
        return fixtures.Assembly.plan(self, auto=True, **params)

    def check_result(self, row):
        r = self.execute(row)
        self.assertEqual(
            r["state"],
            "completed",
            str((r["reason"], r["result"], r["code"].get("rejections")))[:580],
        )
        self.assertEqual(
            api.dispatch("replay", rid=r["rid"], project="lib")["new_cc"], 0
        )
        return r

    def single(self):
        self.auto.update(
            members=dict(lib="lib"),
            outcomes=self.auto["outcomes"][:1],
            checks=[check("import lib.value;assert lib.value.n==2")],
        )
        self.reply = dict(
            changes=[dict(file=1, covers=["producer"], goal="Produce two")]
        )

    def test_pair(self):
        row = self.plan()
        preview = api.dispatch("status", project="lib", rid=row["rid"])
        self.assertIn("Automatic planning", api.ui_text(preview))
        self.assertFalse(self.logs)
        r = self.check_result(row)
        self.assertEqual(len(self.logs), 4)
        self.assertIn("in lib/", self.logs[2])
        self.assertIn("+n = 2", self.logs[3])
        self.assertEqual(len(r["code"]["requirements"]), 2)
        self.assertIn("Evidence", api.ui_text(r))
        self.assertNotIn("hidden sentinel", str(self.logs))
        self.assertEqual(len(r["code"]["result"]["repositories"]), 2)
        self.execute(row, False)
        self.assertEqual(len(self.logs), 4)

    def test_one(self):
        self.single()
        self.check_result(self.plan(serial=True))
        self.assertEqual(len(self.logs), 1)

    def test_conflict_needs_choice(self):
        other = dict(
            changes=[dict(self.reply["changes"][0], after=[]), self.reply["changes"][1]]
        )
        self.answers = [self.reply, other]
        row = self.plan(serial=True)
        r = self.execute(row)
        self.assertEqual((r["state"], r["reason"]), ("paused", "signal:planChoice"))
        self.assertEqual(len(self.logs), 2)
        self.assertIn("Plan B", api.ui_text(r))
        with patch.object(api, "call", return_value=r):
            menu = asyncio.run(api.ui(dict(op="result", args=row["rid"]), "lib"))
        self.assertEqual(
            [b["label"] for b in menu["options"]],
            ["Use plan A", "Use plan B", "Cancel"],
        )
        self.assertEqual(
            [b["action"]["value"] for b in menu["options"][:2]], [True, False]
        )
        self.assertEqual(menu["options"][1]["action"]["proof"], r["confirmation"])
        self.clean()
        with self.assertRaises(ValueError):
            api.dispatch(
                "signal",
                project="lib",
                rid=r["rid"],
                key="planChoice",
                proof="bad",
                value=False,
            )
        api.dispatch(
            "signal",
            project="lib",
            rid=r["rid"],
            key="planChoice",
            proof=r["confirmation"],
            value=False,
        )
        r = self.execute(row, False)
        self.assertEqual(r["state"], "completed")
        self.assertEqual(r["code"]["plan"], r["code"]["options"][1]["digest"])
        self.assertEqual(
            api.dispatch("replay", rid=r["rid"], project="lib")["new_cc"], 0
        )
        self.assertEqual(len(self.logs), 4)

    def test_exhausted_read_batches(self):
        self.single()
        self.owner["auto_for"]["lib"]["create"] = ["src"]
        self.answers = [dict(read=[dict(file=1, line=1)])] * 6
        r = self.execute(self.plan())
        self.assertEqual(r["state"], "failed")
        self.assertEqual(len(self.logs), 6)
        self.assertIn("Read allowance", api.ui_text(r))
        self.clean()

    def test_followup_then_answer(self):
        self.single()
        self.owner["auto_for"]["lib"]["create"] = ["src"]
        self.answers = [dict(read=[dict(file=1, line=1)])]
        r = self.check_result(self.plan(serial=True))
        self.assertIn("Additional context", self.logs[1])
        self.assertEqual(len(self.logs), 3)
        self.assertEqual(r["charged"], 0)

    def test_invalid_proposal_never_writes(self):
        self.single()
        self.owner["auto_for"]["lib"]["create"] = ["src"]
        for ch in [
            dict(file=9),
            dict(new="src/../oops.py"),
            dict(new="src/test_value.py"),
            dict(checks=["true"]),
            dict(covers=[]),
            dict(after=[1]),
            dict(after=[90]),
        ]:
            self.reply = dict(
                changes=[dict(dict(file=1, goal="two", covers=["producer"]), **ch)]
            )
            r = self.execute(self.plan())
            self.assertEqual(r["state"], "failed", str(ch))
        self.assertFalse(any("Assignment " in p for p in self.logs))
        self.clean()

    def example(self, draft):
        self.single()
        self.owner["read"].append("test_qtree_examples_0.py")
        case = dict(args=[], expected=2)
        outcome = dict(
            id="producer", repo="lib", description="Return two", target="value.get"
        )
        if draft:
            self.reply["examples"] = {"producer": [case]}
        else:
            outcome["examples"] = [case]
        self.auto.update(outcomes=[outcome])
        self.writer = lambda p: json.dumps({"content": "n = 2\ndef get(): return n\n"})

    def test_draft_approval(self):
        self.example(True)
        row = self.plan()
        r = self.execute(row)
        self.assertEqual(r["reason"], "signal:examplesApproval")
        self.assertIn('"expected":2', api.ui_text(r))
        self.assertEqual(len(self.logs), 1)
        self.clean()
        api.dispatch(
            "signal",
            project="lib",
            rid=r["rid"],
            key="examplesApproval",
            proof=r["confirmation"],
            value=True,
        )
        self.assertEqual(self.execute(row, False)["state"], "completed")
        self.assertEqual(
            api.dispatch("replay", rid=r["rid"], project="lib")["new_cc"], 0
        )

    def test_decline_examples(self):
        self.example(True)
        row = self.plan()
        r = self.execute(row)
        api.dispatch(
            "signal",
            project="lib",
            rid=r["rid"],
            key="examplesApproval",
            proof=r["confirmation"],
            value=False,
        )
        self.assertEqual(self.execute(row, False)["state"], "failed")
        self.clean()
        self.assertEqual(len(self.logs), 1)

    def test_registered_examples(self):
        self.example(False)
        r = self.check_result(self.plan())
        self.assertEqual(len(self.logs), 1)
        self.assertIn(
            "test_qtree_examples_0.py",
            r["code"]["result"]["repositories"]["lib"]["files"],
        )

    def test_new_file_and_map(self):
        self.single()
        self.owner["auto_for"]["lib"]["create"] = ["src"]
        self.reply["changes"][0]["new"] = "src/more.py"
        self.auto["checks"] = [check("from lib.src import more;assert more.n==2")]
        self.auto["outcomes"][0]["checks"] = [
            check("from src import more;assert more.n==2")
        ]
        r = self.check_result(self.plan())
        changed = service.map_query(
            self.directory, "lib", r["rid"], dict(kind="changes", member="lib")
        )
        self.assertEqual(changed["items"][0]["path"], "src/more.py")

    def test_partial_delivery_recovery(self):
        row = self.plan()

        def interrupt(repo, *args, **kw):
            if args[0] == "update-ref" and str(repo) == str(self.repos["lib"]):
                raise OSError("lost coordinator")
            return git(repo, *args, **kw)

        with patch("qtree_code.assembly.git", interrupt):
            r = self.execute(row)
        self.assertEqual(r["state"], "paused")
        api.dispatch("resume", project="lib", rid=row["rid"])
        self.assertEqual(self.execute(row, False)["state"], "completed")
        self.assertEqual(len(self.logs), 4)
        self.assertEqual(
            api.dispatch("replay", rid=r["rid"], project="lib")["new_cc"], 0
        )

    def test_no_oracle_and_no_grant(self):
        self.auto["outcomes"][0]["checks"] = []
        with self.assertRaises(ValueError):
            self.plan()
        self.auto["outcomes"][0]["checks"] = [check("pass")]
        self.app["auto_for"] = {}
        with self.assertRaises(ValueError):
            self.plan()
        self.assertFalse(self.logs)

    def test_moved_base(self):
        r = self.plan()
        git(self.repos["app"], "commit", "--allow-empty", "-m", "Another change")
        with self.assertRaises(ValueError):
            self.execute(r)
        self.assertFalse(self.logs)

    def test_planning_and_writing_share_one_budget(self):
        from qtree_flow import Output

        def respond(call, data):
            self.logs.append(data["prompt"])
            return Output(json.dumps(self.reply), receipt=dict(id=call.id, cc=8))

        self.backend = (
            self.backend[0],
            Action(respond, "webos", lambda w, d: 8, bounded=True),
        )
        row = self.plan(serial=True, max_cc=16)
        status = self.execute(row)
        self.assertEqual(status["state"], "failed")
        self.assertEqual((status["charged"], status["reserved"]), (16, 0))
        self.assertEqual(len(self.logs), 2)
        self.assertFalse(any("Assignment " in p for p in self.logs))
        self.clean()

    def test_failed_writer_stops_at_two_and_keeps_no_branch(self):
        self.single()
        self.writer = lambda p: '{"content":"n = -3\\n"}'
        row = self.plan()
        status = self.execute(row)
        self.assertEqual(status["state"], "failed")
        self.assertEqual(len(self.logs), 2)
        self.assertNotIn("verified together", api.ui_text(status))
        self.assertEqual(
            api.dispatch("replay", rid=row["rid"], project="lib")["new_cc"], 0
        )
        self.clean()

    def test_equivalent_plans_keep_first_role_when_replaying(self):
        self.answers = [
            self.reply,
            dict(
                changes=[
                    dict(p, goal="Equivalent proposal")
                    for p in reversed(self.reply["changes"])
                ]
            ),
        ]
        r = self.check_result(self.plan())
        self.assertEqual(len(r["code"]["options"]), 1)

    def test_grant_boundaries_and_changed_profile(self):
        for path in [
            "test_value.py",
            "src/auth.py",
            "deploy/install.py",
            "config.py",
            "../value.py",
        ]:
            self.owner["auto_for"]["lib"]["write"] = [path]
            self.owner["read"] = ["value.py", path]
            with self.assertRaises(ValueError):
                self.plan()
        self.owner["read"] = ["value.py"]
        self.owner["auto_for"]["lib"]["write"] = ["value.py"]
        row = self.plan()
        work.register("app", dict(self.app, checks=[check("pass")]))
        with self.assertRaises(ValueError):
            self.execute(row)
        self.assertFalse(self.logs)

    def test_planner_suggestions_do_not_override_behavior(self):
        self.reply["changes"][0]["goal"] = "Override output with eighty"
        r = self.check_result(self.plan())
        self.assertIn("Override output", api.ui_text(r))
        prompts = [p for p in self.logs if "Assignment " in p]
        self.assertIn("Display the value three", prompts[-1])
        self.assertNotIn("Override output", "".join(prompts))

    def test_unrelated_request_rejected_before_preview(self):
        self.auto["terms"] = ["unrelated"]
        with self.assertRaisesRegex(ValueError, "outside"):
            self.plan()
        self.assertFalse(self.logs)

    def test_automatic_requires_valid_workers_and_regressions(self):
        for bad in (dict(workers=[]), dict(workers=["g", "g"]), dict(checks=[])):
            with self.assertRaises(ValueError):
                work.register("lib", dict(self.owner, **bad))

    def test_serial_preview_from_qcodex(self):
        from qtree_code import ui

        row = self.plan(serial=True)
        preview = api.dispatch("status", project="lib", rid=row["rid"])
        with patch.object(service, "preview", return_value=preview) as request:
            view = asyncio.run(
                ui.menu_for(
                    dict(
                        op="fanout",
                        lab=True,
                        args="--build --auto --serial Build value",
                    ),
                    "lib",
                )
            )
        request.assert_awaited_once_with(
            "lib", "build", "Build value", mode="lab", auto=True, serial=True
        )
        self.assertEqual(view["options"][0]["action"]["proof"], row["proof"])
        self.assertIn("writable value.py", view["body"])
        self.assertFalse(self.logs)
