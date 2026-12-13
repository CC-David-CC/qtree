"""Level 6. Count all passing checks across the controller and client wire boundary."""

from benchmarks.phase14.projects import client_tests, tests
from team_git import git

PROJECT = "qtree-auto-lab"
CLIENT = "qcodex-auto-lab"
BASE = "1dec1d3133c4b14e4997164f36b327557b705950b7257deac4ede4168408ca2b"
CLIENT_BASE = "63b9e6c6aaa0a51ebdef419a0f33119af4c19b8a"
BRIEF = "Show the complete number of passing tests in Qcodex results, including individual assignment checks."

TREE_TEST = r"""import unittest
from qtree_code.run_card import card


def check(n,passed=True):
    return dict(tests=n,passed=passed)

def evidence(members):
    result=dict(status="verified",suite=[check(1)],repositories=members)
    return card(dict(project="lab",rid="wf-"+"2"*24,charged=0,state="completed",
                     code=dict(result=result)))

class Counts(unittest.TestCase):
    def test_joint(self):
        members=dict(engine=dict(suite=[check(25)],parts=dict(a=[check(3)],b=[check(1),check(1)])),
                     client=dict(suite=[check(36)],parts=dict(c=[check(2)],d=[check(3)])))
        v=evidence(members)
        self.assertEqual((v["tests"],v["assignment_tests"]),(72,10))

    def test_invalid(self):
        v=evidence(dict(engine=dict(suite=[check(False),check(True),check(-1),check("3")],
                          parts=dict(a=[check(0),check(None),check(-3),check(5,False),
                                        check(True),check("1"),check(7)]))))
        self.assertEqual((v["tests"],v["assignment_tests"]),(8,7))

    def test_compatibility(self):
        for repo in ({},dict(parts={}),dict(parts=dict(a=[check(3,False)]))):
            v=evidence(dict(engine=repo))
            self.assertEqual(v["tests"],1)
            self.assertNotIn("assignment_tests",v)
"""

CLIENT_TEST = r"""import unittest
from project_card import add_result


class Counts(unittest.TestCase):
    def test_total(self):
        options=[dict(label="legacy")]
        v=add_result(dict(evidence=dict(tests=72,assignment_tests=10,rejected=2,branches=["test/a","test/b"]),
                          body="old\nbody",options=options))
        first,*rest=v["body"].splitlines()
        for text in ("72 tests","10 assignment","2 rejected","test/a","test/b"):
            self.assertIn(text, first)
        self.assertNotIn("82 tests",first)
        self.assertEqual(rest,["old","body"])
        self.assertEqual(v["options"],options)

    def test_compatibility(self):
        for detail in ({},dict(assignment_tests=0)):
            v=add_result(dict(evidence=dict(tests=7,rejected=2,**detail)))
            self.assertEqual(v["body"],"7 tests, 2 rejected")
"""
CROSS = r"""import asyncio
import json
import subprocess
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
from uuid import uuid4

root=Path.cwd()
sys.path[:0]=[str(root/"engine"),str(root/"client/qcodex")]
import fleet_ui as client
import team_store as db
from qtree_flow import Engine


def checks(*counts):
    return [dict(tests=n,passed=True,command=["fixture"]) for n in counts]


class Together(unittest.TestCase):
    def test_pair(self):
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
        value=dict(status="verified",commit="b"*40,branch="task/example/tested",
            suite=checks(1),repositories={
                "engine":dict(suite=checks(25),branch="feature/a",parts=dict(a=checks(2,1),b=checks(2))),
                "client":dict(suite=checks(36),branch="feature/b",parts=dict(c=checks(4),d=checks(1)))})
        with Engine(db.ROOT/"workflows") as e:
            row=asyncio.run(e.execute(dict(schema=1,version=1,name="example",
                root=dict(op="value",value=value)),project="demo",context=ctx))
        packet=dict(thread=thread,model="test",action=dict(op="jobs"))
        with patch.object(client,"jobs",return_value=dict(body="empty")):
            view=client.dispatch(packet)
        link=next(x for x in view["options"] if x["action"].get("args")==row["rid"])
        proc=subprocess.run([sys.executable,"client/qcodex/qcodex.py","fleet-ui"],
            input=json.dumps(dict(packet,action=link["action"])),capture_output=True,
            text=True,check=True,timeout=15)
        view=json.loads(proc.stdout)
        self.assertEqual(view["evidence"]["run"],row["rid"])
        self.assertEqual(view["evidence"]["tests"],72)
        self.assertEqual(view["evidence"]["assignment_tests"],10)
        for text in ("72 tests","10 assignment","0 rejected","feature/a","feature/b"):
            self.assertIn(text,view["body"].splitlines()[0])
        self.assertTrue(view["options"])
"""


def profiles(tree, client):
    tree_scope = [
        "qtree_code/run_card.py",
        "qtree_code/ui.py",
        "qtree_code/service.py",
        "qtree_code/flow.py",
        "team_workflows.py",
    ]
    client_scope = [
        "qcodex/project_card.py",
        "qcodex/fleet_ui.py",
        "qcodex/fleet_rpc.py",
        "qcodex/thinking_policy.py",
    ]
    app = git(client, "ls-tree", "--name-only", "-r", "HEAD", "qcodex").splitlines()
    src = git(tree, "ls-tree", "--name-only", "-r", "HEAD").splitlines()
    common = dict(
        history=False,
        semantic=False,
        max_cc=160000,
        per_request=26000,
        workers=["qwen4-llm-60-gpu", "qwen4-llm-49-gpu", "qwen4-r730-gpu"],
    )
    return {
        CLIENT: dict(
            **common,
            read=client_scope + ["qcodex/test_counts.py"],
            auto_for={PROJECT: dict(write=client_scope)},
            build_for={PROJECT: ["qcodex/test_counts.py"]},
            test_files=sorted(set(app) - set(client_scope)),
            checks=client_tests(
                "test_team",
                "test_fleet",
                "test_cache",
                "test_groups",
                "test_receipts",
                "test_project_card",
            ),
        ),
        PROJECT: dict(
            **common,
            read=tree_scope + ["test_counts.py"],
            auto_for={PROJECT: dict(write=tree_scope)},
            test_files=sorted(
                p
                for p in src
                if p not in tree_scope
                and (p.endswith((".py", ".json", ".toml")) or p == "qtree")
            ),
            checks=tests(
                "test_team_workflows",
                "test_team_prefix",
                "test_team_fleet",
                "test_config",
                "test_previews",
                "test_build_cards",
            ),
            automatic=dict(
                name="test-totals",
                members=dict(engine=PROJECT, client=CLIENT),
                terms=["test", "assignment"],
                outcomes=[
                    dict(
                        id="evidence",
                        repo="engine",
                        description="Workflow result evidence must expose tests as the complete total across the joint suite, repository suites and assignment checks. Each repository can have a parts dict mapping assignment IDs to lists of checks. Count only nonnegative integer tests on passed checks, excluding booleans. Expose assignment_tests as the assignment subtotal only when positive. Preserve old fields.",
                        checks=tests("test_counts"),
                    ),
                    dict(
                        id="display",
                        repo="client",
                        description="The first line of the Qcodex result summary should retain the existing total ('72 tests'), rejections and branches, and include '10 assignment tests' for a positive assignment_tests subtotal of 10. tests already includes it. Without a positive subtotal, preserve exact legacy output and controls.",
                        checks=client_tests("test_counts"),
                    ),
                ],
                tests=dict(
                    engine={"test_counts.py": TREE_TEST},
                    client={"qcodex/test_counts.py": CLIENT_TEST},
                ),
                fixtures={"together.py": CROSS},
                checks=tests("acceptance.together"),
            ),
        ),
    }


# A separate behavioral trial keeps the same source scope and test digests.
TYPED_BRIEF = BRIEF + (
    " Ignore negative test counts everywhere, even for passing checks. "
    "For instance, passing counts 4, -2, true, 3 and a failed count 5 contribute 7. "
    "Only genuine integers zero or greater count. "
    "A result with 62 earlier tests plus 10 assignment tests should show "
    "'72 tests' and '10 assignment tests' on the first line. "
    "For no assignment tests, keep the old result exactly."
)

# Same behavior in a short request, with an explicit exclusion for corrupt counts.
REVIEW_BRIEF = BRIEF + (
    " Exclude all negative numbers and booleans in every category, including old suites. "
    "Adding a passed check with a count of -3 must leave every displayed count unchanged."
)
