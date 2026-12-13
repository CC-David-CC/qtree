"""Level 6 acceptance contracts. Use only in independent, pinned lab checkouts."""

from team_git import git

PROJECT = "qtree-build-lab"
CLIENT = "qcodex-build-lab"
BASE = "acbee9e430d0ba77a389fe82a4cc8a52b161b1aee8ba85b3d74b843ca2f09b80"
CLIENT_BASE = "8c2891550efd3cbac897804e4aa7c67baf20eb80"
BRIEF = "Show the latest selected project workflow in Qcodex /jobs. Show its verification evidence in /result while retaining all existing controls."

TREE_TEST = r"""import unittest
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
"""

CLIENT_TEST = r"""import unittest
from unittest.mock import patch
from uuid import uuid4
import fleet_ui as ui
from project_card import add_job, add_result

RID="wf-"+"1"*24
CARD=dict(project="lab",run=RID,state="completed",cc=71,tests=7,rejected=2,branches=["task/one","task/two"])
JOB=dict(label="original",action=dict(op="status",job="job"))

class Formatting(unittest.TestCase):
    def test_jobs(self):
        for view in (dict(body="empty"),dict(options=[JOB])):
            result=add_job(view,CARD)
            row=next(x for x in result["options"] if x["action"].get("op")=="result")
            self.assertEqual(row["action"],dict(op="result",args=RID))
            text=row["label"]+" "+row["detail"]
            for word in ("lab","completed","71 CC"):
                self.assertIn(word,text)
        self.assertIn(JOB,result["options"])

    def test_result(self):
        result=add_result(dict(body="details",evidence=CARD,options=[JOB]))
        self.assertIn("details",result["body"])
        line=result["body"].splitlines()[0]
        for word in ("7 tests","2 rejected","task/one","task/two"):
            self.assertIn(word,line)
        self.assertEqual(result["options"],[JOB])

    def test_old(self):
        for missing in (None,{}):
            self.assertEqual(add_job(dict(body="original"),missing),dict(body="original"))
        self.assertEqual(add_result(dict(body="original")),dict(body="original"))

class Routing(unittest.TestCase):
    def setUp(self):
        self.data=dict(thread=str(uuid4()),model="test",action=dict(op="jobs"))

    def test_preserve_jobs(self):
        with patch.object(ui,"jobs",return_value=dict(options=[JOB])),patch.object(ui,"controller",return_value=dict(latest=CARD)):
            view=ui.dispatch(self.data)
            self.assertIn(JOB,view["options"])
            self.assertTrue(any(x["action"].get("args")==RID for x in view["options"]))
        with patch.object(ui,"jobs",return_value=dict(options=[JOB])),patch.object(ui,"controller",side_effect=RuntimeError):
            self.assertIn(JOB,ui.dispatch(self.data)["options"])
        with patch.object(ui,"jobs",return_value=dict(options=[JOB])),patch.object(ui,"controller",return_value=dict(error="unsupported")):
            self.assertIn(JOB,ui.dispatch(self.data)["options"])

    def test_empty_and_result(self):
        def reply(data):
            op=data["action"]["op"]
            if op=="team-code-latest":
                return dict(latest=CARD)
            if op=="result":
                return dict(body="details",evidence=CARD)
            return dict(body="legacy")
        with patch.object(ui,"jobs",return_value=dict(body="empty")),patch.object(ui,"controller",side_effect=reply):
            view=ui.dispatch(self.data)
            choice=next(x["action"] for x in view["options"] if x["action"].get("args")==RID)
            self.assertIn("7 tests",ui.dispatch(dict(self.data,action=choice))["body"])
"""

CROSS = r'''"""Use real helper subprocesses and isolated state. Only the external job list is stubbed."""
import asyncio
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from uuid import uuid4

root=Path.cwd()
sys.path[:0]=[str(root/"engine"),str(root/"client/qcodex")]
import fleet_ui as client
import team_store as db
from qtree_flow import Engine

class Paired(unittest.TestCase):
    def test_jobs_and_result(self):
        program=Path.home()/".local/bin/qtree"
        program.parent.mkdir(parents=True,exist_ok=True)
        launcher=root/"engine/qtree"
        launcher.chmod(0o700)
        program.symlink_to(launcher)
        thread=str(uuid4())
        db.put("selected",thread,"demo")
        db.put("project","demo",dict(repo=str(root/"engine")))
        ctx=dict(code="code-1",kind="build",brief="pair",base="a"*40,compare=None,
            map="example",read=[],paths=[],workers=[],external=False,requirements=[],
            checks=[],openai=False,codex=[],per_request=0)
        value=dict(status="verified",branch="task/example/tested",commit="b"*40,
            suite=[dict(tests=13,passed=True,command=["fixture"])])
        with Engine(db.ROOT/"workflows") as e:
            row=asyncio.run(e.execute(dict(schema=1,version=1,name="example",
                root=dict(op="value",value=value)),project="demo",context=ctx))
        packet=dict(thread=thread,model="test",action=dict(op="jobs"))
        legacy=dict(label="existing",action=dict(op="status",job="demo"))
        with patch.object(client,"jobs",return_value=dict(options=[legacy])):
            view=client.dispatch(packet)
        self.assertIn(legacy,view["options"])
        link=next(x for x in view["options"] if x["action"].get("args")==row["rid"])
        self.assertIn("demo",link["label"]+" "+link["detail"])
        self.assertIn("0 CC",link["label"]+" "+link["detail"])
        response=client.dispatch(dict(packet,action=link["action"]))
        self.assertEqual(response["evidence"]["run"],row["rid"])
        for text in ("13 tests","0 rejected","task/example/tested"):
            self.assertIn(text,response["body"].splitlines()[0])
        self.assertTrue(response["options"])
        self.assertIn("Decision",response["body"])
        # The actual CLI wire boundary must preserve the evidence too.
        import subprocess
        proc=subprocess.run([sys.executable,"client/qcodex/qcodex.py","fleet-ui"],
            input=json.dumps(dict(packet,action=link["action"])),capture_output=True,
            text=True,check=True,timeout=15)
        self.assertEqual(json.loads(proc.stdout)["evidence"],response["evidence"])
'''


def tests(*modules):
    return [["python3", "-m", "unittest", "-q", *modules]]


def client_tests(*modules):
    return [
        [
            "python3",
            "-c",
            "import os,sys;os.chdir('qcodex');os.execv(sys.executable,[sys.executable,'-m',*sys.argv[1:]])",
            "unittest",
            "-q",
            *modules,
        ]
    ]


def profiles(tree, client):
    tree_sources = ["qtree_code/ui.py", "qtree_code/run_card.py", "test_build_cards.py"]
    client_sources = [
        "qcodex/fleet_ui.py",
        "qcodex/project_card.py",
        "qcodex/test_project_card.py",
    ]
    app = git(client, "ls-tree", "--name-only", "-r", "HEAD", "qcodex").splitlines()
    src = git(tree, "ls-tree", "--name-only", "-r", "HEAD").splitlines()
    workers = ["qwen4-llm-60-gpu", "qwen4-llm-49-gpu", "qwen4-r730-gpu"]
    common = dict(
        history=False, semantic=False, max_cc=160000, per_request=26000, workers=workers
    )
    return {
        CLIENT: dict(
            **common,
            read=client_sources,
            test_files=sorted(set(app) - set(client_sources)),
            checks=client_tests(
                "test_team",
                "test_fleet",
                "test_cache",
                "test_groups",
                "test_receipts",
            ),
            build_for={PROJECT: client_sources},
        ),
        PROJECT: dict(
            **common,
            read=tree_sources,
            test_files=sorted(
                p
                for p in src
                if p not in tree_sources
                and (p.endswith((".py", ".json", ".toml")) or p == "qtree")
            ),
            checks=tests(
                "test_team_workflows",
                "test_team_prefix",
                "test_team_fleet",
                "test_config",
                "test_previews",
            ),
            assembly=dict(
                name="project-jobs",
                members=dict(engine=PROJECT, client=CLIENT),
                parts=[
                    dict(
                        id="summary",
                        repo="engine",
                        path="qtree_code/run_card.py",
                        create=True,
                        goal="Implement Python card(row) for a qtree workflow. Return exactly dict(project=row['project'], run=row['rid'], state=row['state'], cc=row['charged'], tests=count, rejected=len(row['code'].get('rejections',[])), branches=names). result = row['code'].get('result') or {}. Sum integer tests (ignore None) for passed checks across result.suite and every member.suite in result.repositories (dict keyed by alias), default empty. Only when state is completed AND result.status is verified include result.branch if present plus member branch names in alias order. All inputs are dictionaries. Do not include source or prompts.",
                        checks=tests("test_build_cards.Card"),
                    ),
                    dict(
                        id="format",
                        repo="client",
                        path="qcodex/project_card.py",
                        create=True,
                        goal="Implement Python add_job(view, card) and add_result(view). Inputs are dictionaries. If card absent or empty, leave view alone. add_job appends one option to view['options'] (create list and title if absent). Its label and detail must include project, state and '<cc> CC' from card. Option action must be exactly dict(op='result',args=card['run']). add_result reads card from view.get('evidence'). Prepend ONE line to view['body'] with '<tests> tests', '<rejected> rejected' and all names in card['branches'] using its tests and rejected integer values. Preserve body and options. Return the updated view in both functions. No imports from fleet_ui.",
                        checks=client_tests("test_project_card.Formatting"),
                    ),
                    dict(
                        id="server",
                        repo="engine",
                        path="qtree_code/ui.py",
                        needs=["summary"],
                        window=[257, 430],
                        goal="Wire in from .run_card import card. In async menu_for before the project guard, handle a['op']=='team-code-latest': return {'latest': None} if no project, else await service.request(project, 'list') and return {'latest': card(row)} for first row with 'code' and state other than 'preview', or None under latest if none. In completed(row) preserve its existing return menu and add evidence=card(row) as an extra keyword to menu. Use two short exact replacements in the original code.",
                        checks=tests("test_build_cards.Routing"),
                    ),
                    dict(
                        id="adapter",
                        repo="client",
                        path="qcodex/fleet_ui.py",
                        needs=["format", "server"],
                        window=[478, 518],
                        goal="Wire in from project_card import add_job, add_result. In dispatch, for op 'result' return add_result(controller(data)). For op 'jobs' without args keep worker jobs and Team runs. Try controller(dict(data,action={'op':'team-code-latest'})).get('latest') and use add_job(view, latest) to append a link even if view has only a body. Keep old behavior if team controller unavailable, raises RuntimeError or returns no latest. Keep /tree and cancellation unchanged. Use small unique exact edits. Do not call submit or change chat.",
                        checks=client_tests("test_project_card.Routing"),
                    ),
                ],
                tests=dict(
                    engine={"test_build_cards.py": TREE_TEST},
                    client={"qcodex/test_project_card.py": CLIENT_TEST},
                ),
                fixtures={"together.py": CROSS},
                checks=tests("acceptance.together"),
            ),
        ),
    }


# Follow-up run. These are interface examples, separate from the acceptance suite.
TYPED_BRIEF = BRIEF + (
    " Interface contract: each suite is a LIST of check dictionaries, e.g. "
    "[{'passed': True, 'tests': 9}, {'passed': False, 'tests': 5}, "
    "{'passed': True, 'tests': None}] contributes 9. Both top-level and repository "
    "suites use this format. Missing suites are empty lists. Never sum booleans. "
    "A view is a dict with body as a STRING of newline-separated lines and options "
    "as a LIST of dicts. Either may be missing. Keep all old body text and options. "
    "A card has project, state and run strings, integer cc, tests and rejected, "
    "and branches as a list of strings. A missing card leaves the view unchanged. "
    "Keep code concise. In adapters use local imports inside functions and very short "
    "unique anchors for edits. Repository labels are not Python package names."
)

# A separate operator-directed trial specifies both modules' integration points.
WIRING_BRIEF = TYPED_BRIEF + (
    " The qtree functions menu_for and completed have independent local scopes. "
    "Each needs access to card, including completed. The client is flat Python "
    "running in qcodex/, use absolute imports from project_card without leading dots. "
    "For jobs use the value returned by add_job immediately after obtaining view, "
    "before the existing options check. Both empty and populated job lists need "
    "the link. Leave all existing Team runs handling intact. For result wrap "
    "controller(data) with add_result. Limit adapter changes to dispatch."
)

REVIEW_BRIEF = WIRING_BRIEF + (
    " Client review requirements: catch ONLY RuntimeError for the optional "
    "controller lookup. Never catch Exception or BaseException. If creating a "
    "jobs menu use a nonempty title and show the run ID in the detail. Keep "
    "branch names in evidence. In the result display list each distinct branch name once."
)
