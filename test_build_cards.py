import unittest
from unittest.mock import patch
from qtree_code import ui
from qtree_code.run_card import card

RID = "wf-" + "1"*24
RESULT = dict(status="verified",branch="task/"+RID+"/tested",suite=[
    dict(tests=3, passed=True),dict(tests=4,passed=False),dict(tests=None,passed=True)])
ROW = dict(project="lab",rid=RID,state="completed",charged=71,code=dict(
    result=RESULT,rejections=["one", "two"],brief="do not copy"))

class Card(unittest.TestCase):
    def test_counts_and_privacy(self):
        self.assertEqual(card(ROW),dict(project="lab",run=RID,state="completed",
            cc=71,tests=3,rejected=2,branches=[RESULT["branch"]]))

    def test_multi(self):
        result=dict(status="verified",suite=[dict(tests=2,passed=True)],
                    repositories={"b":dict(branch="beta",suite=[dict(tests=3,passed=True)]),
                                  "a":dict(branch="alpha",suite=[dict(tests=1,passed=True)])})
        data=card(dict(ROW,code=dict(result=result)))
        self.assertEqual(data["tests"],6)
        self.assertEqual(data["branches"],["alpha","beta"])

    def test_non_delivery(self):
        for state in ("paused","running","failed","cancelled"):
            self.assertEqual(card(dict(ROW,state=state))["branches"],[])
        self.assertEqual(card(dict(ROW,code=dict(result=None)))["tests"],0)
        self.assertEqual(card(dict(ROW,code=dict(result=dict(RESULT,status="rejected"))))["branches"],[])

class Routing(unittest.IsolatedAsyncioTestCase):
    async def test_latest(self):
        action=dict(op="team-code-latest")
        with patch.object(ui.service, "request", return_value=[dict(ROW, state="preview"), {"rid":"other"}, ROW]) as ask:
            self.assertEqual((await ui.menu_for(action,"lab"))["latest"],card(ROW))
            ask.assert_awaited_once_with("lab","list")
        with patch.object(ui.service, "request", return_value=[]):
            self.assertIsNone((await ui.menu_for(action,"lab"))["latest"])
            self.assertIsNone((await ui.menu_for(action,None))["latest"])

    async def test_result(self):
        with patch("team_workflows.ui_text",return_value="full details"):
            view=ui.completed(ROW)
        self.assertEqual(view["evidence"],card(ROW))
        self.assertEqual(view["body"],"full details")
        self.assertTrue(view["options"])
