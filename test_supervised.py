"""Supervised controls with disposable repositories. No inference or real installs."""

import unittest
from pathlib import Path
from unittest.mock import patch

import team_workflows as api
import test_code as fixture
from qtree_code import flow, work


class Supervised(unittest.TestCase):
    git = fixture.Project.git
    send = fixture.Project.send
    codex = fixture.Project.codex
    run_id = fixture.Project.run_id

    def setUp(self):
        fixture.Project.setUp(self)
        self.p["install"] = dict(
            name="numbers",
            files=["maker.py", "checker.py"],
            checks=[
                ["python3", "-m", "compileall", "-q", "."],
                ["python3", "-c", "import maker;assert maker.make(3)==[0,1,2]"],
            ],
        )
        work.register("lab", self.p)
        self.job = dict(
            kind="fix",
            brief="Apply exact repairs",
            base=self.head,
            edits=[
                dict(path="maker.py", old="n + 1", new="n"),
                dict(path="checker.py", old="==", new="!="),
                dict(path="guide.txt", old="is 1.", new="is 0."),
            ],
        )

    def preview(self, request):
        return flow.plan(
            self.folder, "lab", dict(request, mode="supervised"), backend=self.backend
        )

    def finish(self, row):
        api.dispatch("approve", project="lab", rid=row["rid"], proof=row["proof"])
        r = self.run_id(row["rid"])
        self.assertEqual(
            api.dispatch("replay", project="lab", rid=row["rid"])["new_cc"], 0
        )
        return r

    def test_exact_then_install(self):
        with patch.object(flow, "live", side_effect=AssertionError):
            r = self.finish(self.preview(self.job))
            self.assertEqual(r["state"], "completed", str(r.get("reason")))
            self.assertEqual(r["budget"], 0)
            self.assertFalse(self.calls)
            i = self.preview(dict(kind="install", source_run=r["rid"]))
            dest = Path(i["scope"]["context"]["installation"]["destination"])
            self.assertFalse(dest.exists())
            with self.assertRaises(ValueError):
                api.dispatch("approve", project="lab", rid=i["rid"], proof=r["proof"])
            v = self.finish(i)
            self.assertEqual(v["state"], "completed", str(v.get("reason")))
            self.assertEqual(
                (dest / "maker.py").read_text(),
                self.git("show", r["code"]["result"]["commit"] + ":maker.py") + "\n",
            )
            self.assertEqual(self.git("rev-parse", "HEAD"), self.head)
            with self.assertRaises(ValueError):
                self.preview(dict(kind="install", source_run=r["rid"]))

    def test_selection_only(self):
        self.reply = lambda p: '{"lines":[1]}'
        r = self.finish(self.preview(dict(kind="research", brief="duplicates")))
        result = r["code"]["result"]
        self.assertEqual(result["citations"], r["code"]["catalog"][:1])
        self.assertEqual(len(self.calls), 1)
        self.assertNotIn("private sentinel", self.calls[0])
        self.assertFalse(self.shared)

    def test_no_claims_and_no_invented_ids(self):
        for reply in (
            '{"lines":[1],"claim":"believe me"}',
            '{"lines":[1000]}',
            '{"lines":[true]}',
            '{"lines":[1,1]}',
            '{"lines":[]}',
        ):
            self.reply = lambda p, value=reply: value
            r = self.finish(self.preview(dict(kind="research", brief="duplicates")))
            self.assertEqual(r["code"]["result"]["status"], "inconclusive")
            self.assertEqual(r["code"]["result"]["citations"], [])
            self.assertNotIn("believe me", api.ui_text(r))

    def test_no_match_no_charge(self):
        r = self.finish(self.preview(dict(kind="research", brief="xzyyxyz")))
        self.assertEqual(r["charged"], 0)
        self.assertFalse(self.calls)
        self.assertEqual(r["code"]["result"]["status"], "inconclusive")

    def test_missing_or_untrusted_edits(self):
        for req in [
            dict(kind="build", brief="generate"),
            dict(self.job, base="0" * 40),
            dict(self.job, checks=[]),
            dict(self.job, edits=self.job["edits"][:1]),
            dict(self.job, edits=[dict(path="test_numbers.py", old="foo", new="bar")]),
            dict(
                self.job,
                edits=[
                    dict(self.job["edits"][0], old="mismatch"),
                    *self.job["edits"][1:],
                ],
            ),
        ]:
            with self.assertRaises(ValueError):
                self.preview(req)
        self.assertFalse(self.calls)

    def test_reject_bad_code(self):
        self.job["edits"][0]["new"] = "n + 2"
        r = self.finish(self.preview(self.job))
        self.assertEqual(r["state"], "failed")
        self.assertFalse(self.git("for-each-ref", "refs/heads/task"))
        with self.assertRaises(ValueError):
            self.preview(dict(kind="install", source_run=r["rid"]))

    def test_stale_install_rejected(self):
        r = self.finish(self.preview(self.job))
        i = self.preview(dict(kind="install", source_run=r["rid"]))
        self.git("update-ref", "refs/heads/" + r["code"]["result"]["branch"], self.head)
        with self.assertRaises(ValueError):
            self.finish(i)
