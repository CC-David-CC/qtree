"""Offline project acceptance. Deterministic Python writers never contact WebOS."""

import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import team_store as db
import team_workflows as api
from qtree_code import flow, index, packets, sandbox, service, work
from qtree_flow import Action, Engine, Worker
from team_git import git

PROFILE = Path(__file__).parent / "examples/code/number-lab.json"
FILES = {
    "maker.py": "def make(n):\n    return list(range(n + 1))\n",
    "checker.py": "def duplicates(values):\n    return len(set(values)) == len(values)\n",
    "guide.txt": "The first number is 1.\n",
    "test_numbers.py": """import unittest
from pathlib import Path
from maker import make
from checker import duplicates
class Tests(unittest.TestCase):
    def test_make(self):
        self.assertEqual(make(4), [0,1,2,3])
        self.assertEqual(make(0), [])
    def test_duplicates(self):
        self.assertTrue(duplicates([9,8,9]))
        self.assertFalse(duplicates([9,8]))
    def test_guide(self):
        self.assertEqual(Path("guide.txt").read_text().strip(),"The first number is 0.")
    def test_end_to_end(self):
        self.assertEqual(make(1), [0])
        self.assertFalse(duplicates(make(20)))
        self.assertTrue(duplicates(make(4)+[2]))
""",
}


def change(old, new):
    return json.dumps(dict(old=old, new=new))


def solve(prompt):
    if "Draft 2" in prompt:
        return '{"examples":[{"args":[2],"kwargs":{"start":5},"expected":[5,6]}]}'
    if "File maker.py" in prompt:
        if "start=" in prompt:
            return change(
                "make(n):\n    return list(range(n))",
                "make(n, start=0):\n    return list(range(start, start+n))",
            )
        return change("range(n + 1)", "range(n)")
    if "File checker.py" in prompt:
        return change(" == ", " != ")
    if "File guide.txt" in prompt:
        return change("is 1.", "is 0.")
    if "File USAGE.md" in prompt:
        return change("", "make(n, start=0) · make(3, start=5) returns [5, 6, 7].")
    return json.dumps(
        dict(
            path="checker.py",
            line=1,
            quote="def duplicates(values):",
            claim="The function takes one list.",
            severity="info",
        )
    )


class Project(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        root = Path(t.name)
        p = patch.object(db, "ROOT", root / "state")
        p.start()
        self.addCleanup(p.stop)
        self.folder = api.directory()
        self.repo = root / "repo"
        self.repo.mkdir()
        self.git("init", "-b", "main")
        self.git("config", "user.name", "Tester")
        self.git("config", "user.email", "test@example.invalid")
        for path, text in FILES.items():
            (self.repo / path).write_text(text)
        (self.repo / "unapproved.txt").write_text("private sentinel")
        self.git("add", ".")
        self.git("commit", "-m", "Start")
        self.head = self.git("rev-parse", "HEAD")
        db.put("project", "lab", dict(repo=str(self.repo)))
        self.p = json.loads(PROFILE.read_text())
        self.p.update(semantic=False, coverage=[])
        work.register("lab", self.p)
        self.calls = []
        self.reply = solve
        self.shared = []
        self.backend = (
            [Worker("sample", 3, capabilities=("webos",))],
            Action(self.send, "webos", repeatable=True),
        )

    def git(self, *args):
        return git(self.repo, *args)

    def send(self, call, data):
        self.calls.append(data["prompt"])
        return self.reply(data["prompt"])

    async def codex(self, prompt):
        self.shared.append(prompt)
        return json.dumps({"0": json.loads(change("range(n + 1)", "range(n)"))})

    def start(self, kind="fix", **kwargs):
        row = flow.plan(
            self.folder,
            "lab",
            dict(kind=kind, brief="Check numbers", **kwargs),
            backend=self.backend,
            codex=self.codex,
        )
        api.dispatch("approve", rid=row["rid"], project="lab", proof=row["proof"])
        return self.run_id(row["rid"])

    def run_id(self, rid):
        with flow.Journal(self.folder) as j:
            ctx = j.run(rid)["scope"]["context"]
        with Engine(self.folder, **flow.config(ctx, self.backend, self.codex)) as e:
            asyncio.run(e.run(rid))
        return api.dispatch("status", project="lab", rid=rid)

    def answer(self, row, yes):
        api.dispatch(
            "signal",
            rid=row["rid"],
            project="lab",
            key=row["waiting"]["key"],
            value=yes,
            proof=row["confirmation"],
        )
        return self.run_id(row["rid"])

    def diagnostic(self, test="test_make"):
        check = ["python3", "-m", "unittest", "-q", "test_numbers.Tests." + test]
        profile = dict(
            read=list(FILES),
            checks=[check],
            semantic=False,
            diagnose=dict(paths=["checker.py", "maker.py"], checks=[check]),
        )
        work.register("lab", profile)
        self.reply = lambda p: (
            json.dumps(
                dict(
                    id=2 if "ID 2 maker.py make" in p else 1,
                    line=2,
                    cause="Extra element",
                    alternative="Unexpected argument",
                    change="Use an exclusive upper bound",
                )
            )
            if "Choose one function" in p
            else solve(p)
        )
        return profile

    def test_diagnose_repair_replay(self):
        profile = self.diagnostic()
        row = flow.plan(
            self.folder,
            "lab",
            dict(kind="fix", brief="make returns too many values"),
            backend=self.backend,
        )
        self.assertEqual(row["scope"]["context"]["paths"], profile["diagnose"]["paths"])
        self.assertFalse(self.calls)
        api.dispatch("approve", rid=row["rid"], project="lab", proof=row["proof"])
        status = self.run_id(row["rid"])
        self.assertEqual(status["state"], "completed", status.get("result"))
        self.assertEqual(len(self.calls), 2)
        result = status["code"]["result"]
        self.assertEqual(result["files"], ["maker.py"])
        self.assertEqual(result["diagnosis"]["line"], 2)
        self.assertTrue(result["baseline"][0]["results"][0]["reproduced"])
        self.assertEqual(self.git("rev-parse", "HEAD"), self.head)
        self.assertEqual(
            api.dispatch("replay", project="lab", rid=row["rid"])["new_cc"], 0
        )
        self.run_id(row["rid"])
        self.assertEqual(len(self.calls), 2)

    def test_diagnose_retry_after_rejected_patch(self):
        self.diagnostic()
        original = self.reply
        self.reply = lambda p: (
            change("n + 1", "n + 2") if len(self.calls) == 2 else original(p)
        )
        row = flow.plan(
            self.folder,
            "lab",
            dict(kind="fix", brief="make returns too many values"),
            backend=self.backend,
        )
        api.dispatch("approve", rid=row["rid"], project="lab", proof=row["proof"])
        status = self.run_id(row["rid"])
        self.assertEqual(status["state"], "completed")
        self.assertEqual(len(self.calls), 3)
        self.assertIn("Use an exclusive upper bound", self.calls[1])
        self.assertNotIn("Use an exclusive upper bound", self.calls[2])
        self.assertIn("original failure was reproduced again", self.calls[2])
        self.assertEqual(status["code"]["rejections"], ["Regression failed"])

    def test_diagnose_no_dispatch_without_red(self):
        self.diagnostic("missing_test")
        result = self.start()
        self.assertEqual(result["state"], "failed")
        self.assertEqual(self.calls, [])
        self.assertNotIn("branch", result["code"]["result"])
        self.diagnostic()
        p = self.repo / "maker.py"
        p.write_text(p.read_text().replace("n + 1", "n"))
        self.git("commit", "-am", "Already repaired")
        self.assertEqual(self.start()["state"], "failed")
        self.assertFalse(self.calls)

    def test_diagnose_bad_scope_and_bad_plan(self):
        profile = self.diagnostic()
        for paths in (["test_numbers.py"], ["unapproved.txt"], []):
            with self.assertRaises(ValueError):
                work.register(
                    "lab",
                    dict(profile, diagnose=dict(profile["diagnose"], paths=paths)),
                )
        self.reply = lambda prompt: '{"id":999,"line":1,"command":"true"}'
        row = flow.plan(
            self.folder,
            "lab",
            dict(kind="fix", brief="make too many values"),
            backend=self.backend,
        )
        api.dispatch("approve", rid=row["rid"], project="lab", proof=row["proof"])
        status = self.run_id(row["rid"])
        self.assertEqual(status["state"], "failed")
        self.assertEqual(len(self.calls), 2)
        self.assertFalse(self.git("for-each-ref", "refs/heads/task"))

    def test_diagnose_no_edit_outside_function(self):
        from qtree_code import diagnose

        scope = {"start": 1, "end": 2, "function": "make"}
        text = FILES["maker.py"] + "x = 1\n"
        for new in [
            text.replace("x = 1", "x = 2"),
            text.replace("return", "pass\nx = 3\n    return"),
            text.replace("def make(n)", "def make(n=10)"),
        ]:
            with self.assertRaises(ValueError):
                diagnose.check_region(text, new, scope)

    def test_map_incremental_rename_delete_revert(self):
        paths = [*FILES, "new.py"]

        def build(sha):
            return index.build("lab", str(self.repo), sha, paths, semantic=False)

        original = build(self.head)
        self.assertNotIn("private sentinel", str(original))
        self.assertTrue(
            index.query("lab", original, dict(kind="callers", term="make"))["items"]
        )
        self.git("mv", "maker.py", "new.py")
        self.git("rm", "guide.txt")
        self.git("commit", "-m", "Rename")
        now = build(self.git("rev-parse", "HEAD"))
        self.assertEqual(now["reused"], 2)
        self.assertEqual(
            [x["path"] for x in now["files"]],
            ["checker.py", "new.py", "test_numbers.py"],
        )
        self.assertEqual(build(self.head), original)
        self.assertFalse(
            index.query("lab", now, dict(kind="search", term="sentinel"))["items"]
        )
        for query in (
            dict(kind="source", path="../x"),
            dict(kind="shell"),
            dict(kind="symbols", limit=999),
            dict(kind="files", root="other"),
        ):
            with self.assertRaises(ValueError):
                index.query("lab", now, query)
        with self.assertRaises(ValueError):
            packets.followup(dict(project="lab"), now, [{}] * 4)

    def test_external_scope_and_profile_change(self):
        self.p["external"] = {"external/brief.md": "Held source"}
        work.register("lab", self.p)
        a = flow.scope("lab", dict(kind="research", brief="search"), self.folder)
        b = flow.scope(
            "lab", dict(kind="research", brief="search", external=True), self.folder
        )
        self.assertNotIn("external/brief.md", a["read"])
        self.assertIn("external/brief.md", b["read"])
        self.assertNotEqual(a["map"], b["map"])
        with self.assertRaises(ValueError):
            flow.scope(
                "lab", dict(kind="fix", brief="search", external=True), self.folder
            )
        work.register("lab", dict(self.p, history=False))
        with self.assertRaises(ValueError):
            flow.context_files(a)

    def test_no_unregistered_oracle_or_arbitrary_edit(self):
        for field in ("checks", "examples"):
            with self.assertRaises(ValueError):
                work.register(
                    "lab",
                    dict(
                        self.p,
                        fix=[dict(path="maker.py", goal="proposal", **{field: []})],
                    ),
                )
        for v in [
            dict(old="x", new="y"),
            dict(old="", new="z"),
            dict(old="a", new="foo", path=".git/config"),
        ]:
            with self.assertRaises(ValueError):
                work.apply("xx", v)
        self.assertFalse(sandbox.path_ok("source/../key"))
        with self.assertRaises(ValueError):
            index.clean("api_key=DO_NOT_SHARE")
        with self.assertRaises(ValueError):
            flow.scope("lab", dict(kind="fix", brief="x", max_cc=100001), self.folder)

    def test_research_queries_capped_and_citations_verified(self):
        self.reply = lambda p: json.dumps(
            dict(queries=[dict(kind="source", path="maker.py", limit=2)])
        )
        row = self.start("research", serial=True)
        self.assertEqual(row["code"]["result"]["status"], "inconclusive")
        self.assertEqual(len(self.calls), 18)
        self.assertNotIn("private sentinel", str(self.calls))
        self.reply = lambda p: solve(p).replace("def duplicates", "def fabricated")
        self.assertFalse(self.start("research")["code"]["result"]["findings"])
        self.reply = solve
        row = self.start("research")
        self.assertEqual(len(row["code"]["result"]["findings"]), 3)
        self.assertEqual(
            api.dispatch("replay", project="lab", rid=row["rid"])["new_cc"], 0
        )
        for i in range(3):
            if i < 2:
                api.dispatch(
                    "code-batch",
                    project="lab",
                    rid=row["rid"],
                    params=[dict(kind="symbols")],
                )
            else:
                with self.assertRaises(ValueError):
                    api.dispatch(
                        "code-batch",
                        project="lab",
                        rid=row["rid"],
                        params=[dict(kind="symbols")],
                    )
        with self.assertRaises(ValueError):
            api.dispatch(
                "signal",
                project="lab",
                rid=row["rid"],
                key="openaiApproval",
                value=True,
            )

    def test_reader_packet_uses_bounded_suffix(self):
        ctx = flow.scope(
            "lab", dict(kind="research", brief="duplicates " * 100), self.folder
        )
        m, files, _ = flow.context_files(ctx)
        prompt = packets.reader_packet(ctx, m, files, ctx["requirements"][0])
        self.assertLessEqual(len(prompt.encode()), 780)

    def test_no_missing_execution_falsely_counted(self):
        self.assertFalse(sandbox.check({}, "python3 -c pass".split())["reproduced"])
        with patch(
            "qtree_code.sandbox.run",
            return_value=(1, "", "ImportError: missing requirement"),
        ):
            row = self.start()
            self.assertFalse(row["code"]["probe"]["ready"])
            self.assertFalse(self.calls)
        self.assertEqual(self.git("branch", "--format=%(refname:short)"), "main")

    def test_all_jobs_and_restart(self):
        fixed = self.start()
        self.assertEqual(fixed["state"], "completed")
        result = fixed["code"]["result"]
        self.assertEqual(result["suite"][0]["tests"], 4)
        self.assertEqual(len(result["baseline"]), 3)
        self.assertEqual(self.git("rev-parse", result["branch"]), result["commit"])
        build = self.start("build", base_run=fixed["rid"])
        self.assertEqual(build["reason"], "signal:examplesApproval")
        self.assertEqual(len(self.calls), 3)
        with self.assertRaises(ValueError):
            api.dispatch(
                "signal",
                project="lab",
                rid=build["rid"],
                key="examplesApproval",
                value=True,
                proof="stale",
            )
        built = self.answer(build, True)
        self.assertEqual(built["code"]["result"]["suite"][0]["tests"], 8)
        self.assertEqual(self.git("rev-parse", "HEAD"), self.head)
        self.assertEqual(self.git("status", "--porcelain"), "")
        self.assertEqual(self.git("worktree", "list").count(str(self.repo)), 1)
        self.assertEqual(
            self.run_id(built["rid"])["code"]["result"], built["code"]["result"]
        )
        self.assertEqual(len(self.calls), 5)
        self.reply = lambda p: solve(p).replace("takes one list", "breaks a test")
        review = self.start("review", base_run=fixed["rid"])
        self.assertEqual(review["code"]["result"]["checks"][0]["tests"], 4)
        self.assertTrue(
            all(
                x["interpretation"] == "not reproduced"
                for x in review["code"]["result"]["findings"]
            )
        )
        self.assertEqual(
            len(
                self.start("research", base_run=fixed["rid"])["code"]["result"][
                    "findings"
                ]
            ),
            3,
        )

    def test_drafted_examples_require_explicit_decision(self):
        del self.p["build"][0]["examples"]
        work.register("lab", self.p)
        row = self.start("build")
        self.assertEqual(
            row["code"]["requirements"][0]["examples"][0]["expected"], [5, 6]
        )
        self.assertEqual(self.answer(row, False)["state"], "failed")
        self.assertEqual(len(self.calls), 1)

    def test_openai_share_exact_once_and_decline(self):
        def reply(prompt):
            if "maker.py (verbatim)" in prompt:
                return change("range(n + 1)", "range(n + 2)")
            return solve(prompt)

        self.reply = reply
        first = self.start()
        self.assertEqual(first["reason"], "signal:openaiApproval")
        self.assertEqual(len(self.calls), 4)
        self.assertFalse(self.shared)
        self.assertEqual(self.answer(first, False)["state"], "failed")
        self.assertFalse(self.shared)
        row = self.start(serial=True)
        prompt = row["code"]["sharing"]["prompt"]
        self.assertNotIn("private sentinel", prompt)
        self.assertNotIn("File guide.txt", prompt)
        self.assertEqual(self.answer(row, True)["code"]["result"]["status"], "verified")
        self.assertEqual(self.shared, [prompt])

    def test_independent_generated_regression(self):
        self.p["fix"] = [
            dict(
                path="maker.py",
                goal="Return n numbers",
                target="maker.make",
                examples=[dict(args=[3], expected=[0, 1, 2])],
            )
        ]
        self.p["checks"] = [
            [
                "python3",
                "-m",
                "unittest",
                "-q",
                "test_numbers.Tests.test_make",
                "test_qtree_examples_0",
            ]
        ]
        work.register("lab", self.p)
        row = self.start()
        result = row["code"]["result"]
        self.assertEqual(result["status"], "verified")
        self.assertIn("test_qtree_examples_0.py", result["files"])
        self.assertTrue(result["baseline"][0]["results"][0]["reproduced"])
        self.assertEqual(self.start(base_run=row["rid"])["state"], "failed")

    def test_relocate_profile_and_regenerate_index(self):
        import team_git
        import team_move

        db.put(
            "project", "lab", team_git.policy(self.repo, ["maker.py"], [], None, None)
        )
        row = self.start("research")
        box = self.repo.parent / "export"
        proof = team_move.pack("lab", box)
        with patch.object(db, "ROOT", self.repo.parent / "destination"):
            target = self.repo.parent / "new"
            team_move.restore("lab", box, target, proof["digest"])
            self.assertEqual(work.policy("lab"), (str(target), self.p))
            team_move.command("activate", "lab")
            m = service.map_query(
                api.directory(), "lab", row["rid"], {"kind": "summary"}
            )
            self.assertEqual(m["revision"], self.head)
            self.assertEqual(m["id"], row["code"]["map"])

    def test_bound_parent_cannot_follow_revisions(self):
        from qtree_code import parent

        ctx = flow.scope("lab", dict(kind="research", brief="duplicates"), self.folder)
        m, files, _ = flow.context_files(ctx)
        bound = parent.binding(
            ctx, ["checker.py", "maker.py", "test_numbers.py", "guide.txt"]
        )
        cpu = "sample-cpu"
        db.put("code-parent", parent.key("lab", cpu, bound), dict(binding=bound))
        self.assertEqual(parent.find(ctx, cpu), dict(binding=bound))
        self.assertIsNone(parent.find(dict(ctx, base="0" * 40), cpu))
        self.assertIsNone(parent.find(dict(ctx, profile="changed"), cpu))
        self.assertIsNone(parent.find(dict(ctx, read=["maker.py"]), cpu))
        prompt = packets.reader_packet(
            ctx, m, files, ctx["requirements"][0], shared=bound
        )
        self.assertIn("checkpoint lines", prompt)
        self.assertNotIn("def duplicates", prompt)

    def test_approval_must_match_current_packet(self):
        self.reply = lambda p: "not json"
        row = self.start()
        with self.assertRaises(ValueError):
            api.dispatch(
                "signal",
                project="lab",
                rid=row["rid"],
                key="openaiApproval",
                value=True,
                proof=row["proof"],
            )
        with self.assertRaises(ValueError):
            api.dispatch(
                "signal",
                project="lab",
                rid=row["rid"],
                key="openaiApproval",
                value=1,
                proof=row["confirmation"],
            )
        self.assertFalse(self.shared)

    def test_measured_results_distinct_from_static_links(self):
        with patch("qtree_code.sandbox.run", return_value=(1, "", "no instrument")):
            self.assertEqual(
                index.measure(FILES, [["python", "-m", "unittest"]]),
                [
                    dict(
                        command=["python", "-m", "unittest"],
                        proof="unresolved",
                        hits={},
                    )
                ],
            )

    def test_combination_failure_no_branch(self):
        self.p["checks"] = [["python3", "-c", "raise SystemExit(1)"]]
        work.register("lab", self.p)
        self.assertEqual(self.start()["code"]["result"]["status"], "rejected")
        self.assertEqual(self.git("branch", "--format=%(refname:short)"), "main")


@unittest.skipUnless(
    (sandbox.TOOLS / "node_modules").exists(),
    "Install the home analysis tools to run the multilingual qualification",
)
class Languages(unittest.TestCase):
    def test_six_backends_and_measured_hits(self):
        tests = [
            (
                "python",
                "sample.py",
                "def twice(n: int):\n    return 2*n\nassert twice(2)==4\n",
            ),
            (
                "rust",
                "main.rs",
                "fn twice(n:i32)->i32 {2*n}\nfn main(){let result=twice(2);assert_eq!(result,4);}\n",
            ),
            (
                "cpp",
                "test.cpp",
                "int twice(int n){return n*2;}\nint main(){return twice(2)!=4;}\n",
            ),
            (
                "c",
                "test.c",
                "int twice(int n){return n*2;}\nint main(){return twice(2)!=4;}\n",
            ),
            (
                "v8",
                "test.js",
                "function twice(n){return 2*n;}\nif(twice(2)!=4)throw Error();\n",
            ),
            (
                "v8",
                "test.ts",
                "function twice(n:number):number{return 2*n;}\nif(twice(2)!=4)throw Error();\n",
            ),
        ]
        for mode, path, text in tests:
            with self.subTest(path=path):
                files = {path: text}
                parsed = index.parse(files)
                self.assertIn("twice", [s["name"] for s in parsed[path]["symbols"]])
                facts, issues = index.analyze(files, parsed)
                self.assertEqual(issues, [])
                self.assertTrue(
                    any(
                        e["kind"] == "calls"
                        and e["name"] == "twice"
                        and e["proof"] == "confirmed"
                        for e in index.build_edges(files, parsed, facts)
                    )
                )
                coverage = index.measure(files, [[mode, path]])[0]
                self.assertEqual(coverage["proof"], "observed")
                self.assertIn(2, coverage["hits"][path])
