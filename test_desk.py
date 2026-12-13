"""Operator and agent boundaries, placement on disposable clones and cache safety."""

import asyncio
import http.client
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import urlsplit

import team
import team_desk
import team_store as db
import test_supervised
from qtree_code import copies, desk, managed, placement, supervised
from team_git import git


class Browser(unittest.TestCase):
    def test_only_local_operator_sees_folder_for_project_source(self):
        query = dict(op="map", project="lab", params=dict(kind="files"))
        source = dict(revision="abc", items=[])
        with (
            patch.object(team, "projects", return_value={"lab": db.HOME}),
            patch.object(desk.service, "request", return_value=source),
            patch.object(db, "get", return_value={"repo": "/work/lab"}) as local,
        ):
            self.assertEqual(
                asyncio.run(desk.request(query, agent=False))["checkout"], "/work/lab"
            )
            local.assert_called_once_with("project", "lab")
            self.assertNotIn("checkout", source)
            self.assertNotIn("checkout", asyncio.run(desk.request(query, agent=True)))
            result = asyncio.run(desk.request(dict(query, rid="job"), agent=False))
            self.assertNotIn("checkout", result)
            local.return_value = None
            self.assertNotIn("checkout", asyncio.run(desk.request(query, agent=False)))

    def test_dual_role_uses_enrolled_metrics_once(self):
        import fleet_config

        config = fleet_config.Fleet(
            frozenset(["both"]), {}, {}, frozenset(["both", "compute"])
        )
        with (
            patch.object(team, "FLEET", config),
            patch.object(
                team,
                "request",
                return_value={"host": "both", "resources": {"free": 42}},
            ),
            patch.object(desk.subprocess, "run") as probe,
        ):
            probe.return_value.stdout = b'{"free":52}'
            result = asyncio.run(desk.fleet())
            self.assertEqual(result["inference_hosts"], ["both", "compute"])
            self.assertEqual(result["hosts"][0]["resources"]["free"], 42)
            self.assertEqual(desk.gauges(separate=True), {"compute": {"free": 52}})
            probe.assert_called_once()
            self.assertIn("compute", probe.call_args.args[0])
            self.assertEqual(set(desk.gauges()), {"both", "compute"})

    def test_session_boundary(self):
        controller, url = team_desk.server(agent=True, project="lab")
        self.addCleanup(controller.server_close)
        t = threading.Thread(target=controller.serve_forever, daemon=True)
        t.start()
        self.addCleanup(controller.shutdown)
        uri = urlsplit(url)
        headers = {
            "Origin": "http://" + uri.netloc,
            "Authorization": "Bearer " + uri.fragment,
            "Content-Type": "application/json",
        }

        def ask(data, **extra):
            conn = http.client.HTTPConnection(uri.netloc, timeout=5)
            try:
                conn.request("POST", "/api", data, headers={**headers, **extra})
                resp = conn.getresponse()
                self.assertIn(
                    "frame-ancestors 'none'", resp.getheader("Content-Security-Policy")
                )
                return resp.status, json.loads(resp.read())
            finally:
                conn.close()

        req = '{"op":"init"}'
        with patch.object(team, "projects", return_value={"lab": db.HOME}):
            initial = ask(req)[1]
            self.assertTrue(initial["agent"])
            self.assertEqual(initial["initialProject"], "lab")
            with patch.object(team, "projects", return_value={"other": db.HOME}):
                self.assertEqual(ask(req)[0], 400)
            for bad in (
                dict(Origin="null"),
                dict(Host="localhost"),
                dict(Authorization=""),
                {"Content-Type": "text/plain"},
            ):
                self.assertEqual(ask(req, **bad)[0], 403)
            self.assertEqual(ask('{"op":"init","op":"fleet"}')[0], 400)
            self.assertEqual(ask('{"op":"server"}')[0], 400)
            self.assertEqual(
                ask(
                    '{"op":"preview","project":"lab","params":{"kind":"install","brief":"untrusted"}}'
                )[0],
                400,
            )
        for asset in ("/", "/desk.css", "/desk.js", "/../team.py"):
            conn = http.client.HTTPConnection(uri.netloc, timeout=5)
            conn.request("GET", asset)
            r = conn.getresponse()
            self.assertEqual(r.status, 404 if ".." in asset else 200)
            self.assertNotIn(uri.fragment.encode(), r.read())
            conn.close()

    def test_stop_is_instance_bound_and_fails_closed(self):
        state = dict(kind="codex", state="active", instance="fresh")
        with (
            patch.object(managed, "describe", return_value=state),
            patch.object(managed, "command") as run,
            patch.object(managed, "can_stop", return_value=False),
            tempfile.TemporaryDirectory() as d,
            patch.object(db, "ROOT", Path(d)),
        ):
            for kind, instance in (
                ("codex", "old"),
                ("qcodex;ls", "fresh"),
                ("codex", "fresh"),
            ):
                with self.assertRaises(ValueError):
                    managed.control(dict(action="stop", kind=kind, instance=instance))
            run.assert_not_called()

    def test_reply_format_is_pinned(self):
        old = dict(catalog=[{"id": 1}])
        ctx = dict(old, allow_json_block=True)
        tick = chr(96) * 3
        value = tick + 'json\n{"lines":[1]}\n' + tick
        self.assertEqual(supervised.selected(old, value)[0], [])
        self.assertEqual(supervised.selected(ctx, value)[0], old["catalog"])
        for text in (
            value + " more",
            value + value,
            "prefix " + value,
            value.replace("[1]", "[4]"),
            value.replace("[1]", '[1],"claim":1'),
        ):
            self.assertEqual(supervised.selected(ctx, text)[0], [])


class Moves(unittest.TestCase):
    for_method = test_supervised.Supervised
    git = for_method.git
    send = for_method.send
    codex = for_method.codex
    run_id = for_method.run_id
    preview = for_method.preview
    finish = for_method.finish

    def setUp(self):
        self.for_method.setUp(self)
        self.clone = self.repo.parent / "mirror"
        git(self.repo, "clone", "-q", "--no-local", str(self.repo), str(self.clone))
        placement.enroll("lab", self.clone, self.p)
        self.row = self.preview(self.job)
        self.rid = self.row["rid"]
        self.area = copies.folder(self.rid)
        fleet = patch.object(
            team, "FLEET", type("Fleet", (), dict(clients=[db.HOME]))()
        )
        fleet.start()
        self.addCleanup(fleet.stop)
        m = patch.object(
            managed,
            "describe",
            side_effect=lambda kind: dict(kind=kind, state="off", instance=""),
        )
        m.start()
        self.addCleanup(m.stop)
        room = patch.object(copies, "FLOOR", 0)
        room.start()
        self.addCleanup(room.stop)

    def transfer(self, mode="keep", rev=0):
        return asyncio.run(
            placement.dispatch(
                "lab",
                self.rid,
                dict(scope="files", mode=mode, host=db.HOME, revision=rev),
            )
        )

    def test_copy_queue_existing_approval_only(self):
        self.assertTrue(self.transfer("copy")["waiting"])
        asyncio.run(placement.maintenance())
        self.assertFalse(self.area.exists())
        r = self.finish(self.row)
        result = r["code"]["result"]
        asyncio.run(placement.maintenance())
        self.assertEqual(git(self.area, "rev-parse", "HEAD"), result["commit"])
        self.assertIsNone(placement.route(self.rid)["files"])
        self.assertEqual(db.get("desk-copy", self.rid)["state"], "inactive")
        with self.assertRaisesRegex(ValueError, "Placement changed"):
            self.transfer()
        self.assertEqual(self.transfer(rev=1)["route"]["files"]["state"], "active")
        with patch.object(copies, "FLOOR", 2**62):
            self.assertFalse(copies.collect())
        self.assertEqual(self.git("rev-parse", "HEAD"), self.head)
        self.assertFalse(self.calls)

    def test_modified_or_open_inactive_copy_survives_pressure(self):
        result = self.finish(self.row)["code"]["result"]
        self.transfer("copy")
        row = db.get("desk-copy", self.rid)
        for path in (self.area / "maker.py", self.area / "untracked.txt"):
            original = path.read_bytes() if path.exists() else None
            path.write_text("user edits")
            with self.assertRaises(ValueError):
                copies.prune(row)
            if original is None:
                path.unlink()
            else:
                path.write_bytes(original)
        with (
            (self.area / "maker.py").open(),
            self.assertRaisesRegex(ValueError, "another process"),
        ):
            copies.prune(row)
        with patch.object(copies, "FLOOR", 2**62):
            self.assertEqual(copies.collect(), [self.rid])
        self.assertFalse(self.area.exists())
        self.assertTrue(self.clone.exists())
        self.assertEqual(self.git("rev-parse", result["branch"]), result["commit"])

    def test_bad_destination_keeps_branch_and_original(self):
        self.finish(self.row)
        (self.clone / "maker.py").write_text("user changes")
        with self.assertRaisesRegex(ValueError, "checkout changed"):
            self.transfer("clean")
        self.assertIsNone(placement.route(self.rid)["files"])
        self.assertEqual((self.clone / "maker.py").read_text(), "user changes")
        self.assertFalse(self.area.exists())

    def test_bad_digest_or_changed_test_blocks_move(self):
        self.finish(self.row)
        data = placement.job("lab", self.rid)[2]
        with self.assertRaises(ValueError):
            copies.verify(
                str(self.clone), self.p, dict(data, tree="0" * 40, base=self.head)
            )
        with (
            patch("qtree_code.copies.sandbox.check", return_value=dict(passed=False)),
            self.assertRaisesRegex(ValueError, "Destination tests"),
        ):
            self.transfer()
        self.assertFalse(self.area.exists())

    def test_agent_cannot_trigger_operator_controls(self):
        request = dict(project="lab", rid=self.rid)
        info = asyncio.run(desk.request(dict(request, op="status"), agent=True))
        self.assertNotIn("proof", info)
        for op in ("pause", "resume", "cancel", "approve", "install", "place"):
            with self.assertRaises(ValueError):
                asyncio.run(
                    desk.request(
                        dict(request, op=op, proof=self.row["proof"]), agent=True
                    )
                )
        with self.assertRaisesRegex(ValueError, "fresh preview"):
            asyncio.run(
                desk.request(dict(request, op="approve", proof="stale"), agent=False)
            )
        self.assertFalse(self.area.exists())

    def test_ticket_restricts_host_actions(self):
        request = dict(project="lab", rid=self.rid, verb="release", clean=True)
        with self.assertRaises(ValueError):
            asyncio.run(placement.receive(request))
        with (
            patch.object(team, "home", return_value="other"),
            patch.object(team, "request", autospec=True, return_value="bad"),
            self.assertRaisesRegex(ValueError, "did not request"),
        ):
            asyncio.run(placement.receive(request))

    def test_queue_pause_resume_and_cancel(self):
        def send(op, **params):
            return asyncio.run(
                desk.request(
                    dict(op=op, rid=self.rid, project="lab", **params), agent=False
                )
            )

        self.assertEqual(send("approve", proof=self.row["proof"])["state"], "queued")
        self.assertEqual(send("pause")["reason"], "pause")
        self.assertEqual(send("resume")["state"], "queued")
        send("cancel")
        self.assertEqual(self.run_id(self.rid)["state"], "cancelled")
        self.assertFalse(self.calls)

    def test_restart_releases_only_previous_instance(self):
        key = "codex-" + self.rid
        db.put("desk-seat", key, dict(instance="old", thread="fixture", active=True))
        with (
            patch.object(
                managed, "describe", return_value=dict(state="active", instance="new")
            ),
            patch("qtree_code.activity.observe") as observe,
        ):
            for op in ("idle", "detach"):
                res = asyncio.run(
                    managed.seat(op, self.rid, "lab", "codex", "old", None)
                )
                self.assertEqual(res["state"], "retired")
            self.assertFalse(db.get("desk-seat", key)["active"])
            with self.assertRaises(ValueError):
                asyncio.run(managed.seat("bind", self.rid, "lab", "codex", "old", None))
            observe.assert_not_called()

    def test_legacy_cannot_be_upgraded_by_move(self):
        self.assertEqual(
            placement.assigned_access({"server": {"kind": "codex"}}), "read-only"
        )
        self.assertIsNone(placement.assigned_access({"server": None}))
        self.assertEqual(
            placement.assigned_access({"server": None, "access": "yolo"}), "yolo"
        )
        with self.assertRaisesRegex(ValueError, "Conflicting"):
            placement.assigned_access(
                {"server": {"access": "workspace-write"}, "access": "yolo"}
            )
        db.put("desk-settings", "access", "yolo")
        db.put(
            "desk-route",
            self.rid,
            dict(revision=0, files=None, server={"kind": "codex"}),
        )
        with self.assertRaisesRegex(ValueError, "original job access"):
            asyncio.run(
                placement.dispatch(
                    "lab",
                    self.rid,
                    dict(
                        scope="server",
                        mode="keep",
                        host=db.HOME,
                        revision=0,
                        kind="codex",
                        instance="new",
                        access="yolo",
                    ),
                )
            )

    def test_reject_unverified_grant_and_approval(self):
        ok = dict(
            cwd="/tmp/test",
            approvalPolicy="never",
            sandbox={"type": "dangerFullAccess"},
        )
        managed.check_access("yolo", ok, ok["cwd"])
        for change in [
            dict(approvalPolicy="on-request"),
            dict(cwd="/elsewhere"),
            dict(sandbox={"type": "readOnly"}),
        ]:
            with self.assertRaisesRegex(ValueError, "Destination"):
                managed.check_access("yolo", ok | change, ok["cwd"])
        with self.assertRaises(ValueError):
            managed.check_access(
                "workspace-write",
                dict(
                    ok,
                    approvalPolicy="on-request",
                    approvalsReviewer="user",
                    sandbox=dict(type="workspaceWrite", networkAccess=True),
                ),
                ok["cwd"],
            )

    def test_queued_assignment_preserves_original_across_server_changes(self):
        from uuid import uuid4

        threads = {}
        starts = []

        def server(kind):
            return dict(
                kind=kind,
                state="active",
                instance=kind + "-1",
                socket="unix:///private",
            )

        async def observe(_server, visit):
            async def rpc(_seq, method, params):
                if method == "thread/loaded/list":
                    return dict(data=list(threads))
                if method == "thread/start":
                    starts.append(params)
                    tid = str(uuid4())
                    threads[tid] = dict(
                        id=tid,
                        ephemeral=True,
                        cwd=params["cwd"],
                        status=dict(type="idle"),
                    )
                    return dict(
                        thread=threads[tid],
                        approvalPolicy=params["approvalPolicy"],
                        sandbox=dict(type="workspaceWrite"),
                        cwd=params["cwd"],
                        approvalsReviewer="user",
                    )
                self.assertEqual(method, "thread/read")
                return dict(thread=threads[params["threadId"]])

            return await visit(rpc)

        def assign(kind, scope="server", **params):
            mode = params.pop("mode", "keep")
            req = dict(
                host=db.HOME,
                scope=scope,
                mode=mode,
                revision=placement.route(self.rid)["revision"],
                kind=kind,
                instance=kind + "-1",
                **params,
            )
            return asyncio.run(placement.dispatch("lab", self.rid, req))

        with (
            patch.object(managed, "describe", side_effect=server),
            patch("qtree_code.activity.observe", side_effect=observe),
        ):
            self.assertEqual(managed.access_choices(), ["read-only"])
            with self.assertRaisesRegex(ValueError, "cannot preserve"):
                assign("qcodex", access="yolo")
            db.put("desk-settings", "access", "workspace-write")
            self.assertTrue(assign("qcodex", "both")["waiting"])
            self.assertFalse(starts)
            db.put("desk-settings", "access", "yolo")
            self.finish(self.row)
            asyncio.run(placement.maintenance())
            route = placement.route(self.rid)
            self.assertEqual(route["access"], "workspace-write")
            self.assertEqual(route["server"]["cwd"], str(self.area))
            self.assertEqual(starts[0]["approvalPolicy"], "on-request")
            self.assertEqual(starts[0]["sandbox"], "workspace-write")
            with self.assertRaisesRegex(ValueError, "original job access"):
                assign("codex", access="yolo")
            tid = route["server"]["thread"]
            threads[tid]["status"]["type"] = "active"
            with self.assertRaisesRegex(ValueError, "Active"):
                assign("codex")
            self.assertEqual(placement.route(self.rid), route)
            threads[tid]["status"]["type"] = "idle"
            target = assign("codex")["route"]
            self.assertEqual(target["server"]["kind"], "codex")
            self.assertEqual(target["server"]["access"], "workspace-write")
            self.assertEqual(starts[0], starts[1])
            assign("codex", mode="detach")
            self.assertIsNone(placement.route(self.rid)["server"])
            self.assertEqual(placement.route(self.rid)["access"], "workspace-write")
            with self.assertRaisesRegex(ValueError, "original job access"):
                assign("codex", access="yolo")
            self.assertFalse(self.calls)

    def test_yolo_never_uses_caller_paths(self):
        db.put("desk-settings", "access", "yolo")
        with self.assertRaisesRegex(ValueError, "active verified"):
            managed.job_directory(
                self.rid,
                "lab",
                dict(host=db.HOME, path="/", commit=self.head),
                self.repo,
            )
        self.assertEqual(
            managed.job_directory(
                self.rid,
                "lab",
                dict(host="other", path="/", commit=self.head),
                self.repo,
            ),
            self.repo,
        )
