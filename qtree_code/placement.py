"""Placement keeps one decision journal and one tested branch at the project home."""

from __future__ import annotations

import asyncio
import time

import team
import team_store as db
import team_workflows as api
from qtree_flow import Journal
from qtree_flow.policies import digest
from qtree_flow.spec import RUN
from qtree_harness.registry import keys
from team_git import git

from . import copies, managed, supervised, work


def enroll(project, path, config):
    home = team.home(project)
    repo = path.expanduser().resolve(strict=True)
    if not config.get("checks") or not config.get("read"):
        raise ValueError("Register a checkout with the same test profile as its home")
    base = git(repo, "rev-parse", "HEAD")
    item = dict(
        home=home, repo=str(repo), config=config, base=base, profile=digest(config)
    )
    copies.inspect_checkout(item)
    with copies.lock("desk-local"):
        if db.get("desk-enrolled", project) != item and any(
            x["project"] == project for x in db.all_items("desk-copy").values()
        ):
            raise ValueError("Keep the enrollment stable while it owns worktrees")
        db.put("desk-enrolled", project, item)
    return dict(project=project, base=base, profile=item["profile"])


def ticket(project, rid, destination):
    host = destination
    if (
        team.home(project) != db.HOME
        or not RUN.fullmatch(rid)
        or host not in team.FLEET.clients
    ):
        raise ValueError("Unknown placement ticket")
    item = db.get("desk-ticket", rid + "-" + host)
    if not item or item["expires"] < time.time():
        raise ValueError("Placement ticket expired")
    return item["hash"]


async def receive(payload):
    if payload["verb"] != "inspect":
        # Relay SSH can identify the relay. Verify the whole request with the registered home.
        home = team.home(payload["project"])
        if home == db.HOME:
            raise ValueError("Cannot write directly to the project home")
        expected = await team.request(
            home,
            "desk-ticket",
            project=payload["project"],
            rid=payload["rid"],
            destination=db.HOME,
        )
        if expected != digest(payload):
            raise ValueError("Project home did not request this operation")
    return await asyncio.to_thread(local, **payload)


def local(project, rid, verb, base, profile, **options):
    if not isinstance(rid, str) or not RUN.fullmatch(rid):
        raise ValueError("Invalid workflow")
    item = db.get("desk-enrolled", project)
    if (
        not item
        or (item["base"], item["profile"]) != (base, profile)
        or item["home"] != team.home(project)
    ):
        raise ValueError("Checkout or profile is not enrolled at this revision")
    with copies.lock("desk-local"):
        repo = copies.inspect_checkout(item)
        row = db.get("desk-copy", rid)
        if row and row["project"] != project:
            raise ValueError("This ID belongs to another project")
        if verb == "inspect":
            if row:
                copies.valid(row)
            return dict(
                host=db.HOME,
                ready=True,
                root=str(copies.folder(rid)),
                repo=repo,
                copy=copies.describe(row) if row else None,
                managed=[managed.describe(k) for k in managed.KINDS],
                access_choices=managed.access_choices(),
            )
        if verb == "prepare":
            return copies.prepare(
                item,
                rid,
                dict(options["data"], base=base, project=project),
                options["pin"],
            )
        if verb == "check":
            if (
                not row
                or row["state"] != "active"
                or row["commit"] != options["commit"]
            ):
                raise ValueError("Active copy unavailable")
            copies.valid(row, require_idle=True)
            return copies.describe(row)
        if verb == "release":
            return copies.release(rid, options["commit"], options["clean"])
        if verb in ("bind", "idle", "detach"):
            return asyncio.run(
                managed.seat(
                    verb,
                    rid,
                    project,
                    options["kind"],
                    options["instance"],
                    options.get("workspace"),
                    access=options.get("access", "read-only"),
                    expected=options.get("expected"),
                )
            )
    raise ValueError("Unknown placement operation")


def job(project, rid):
    if team.home(project) != db.HOME or not RUN.fullmatch(rid):
        raise ValueError("Use the project home")
    with Journal(api.directory()) as j:
        r = j.run(rid)
    c = r["scope"].get("context") or {}
    if (
        r["project"] != project
        or c.get("supervised") != supervised.VERSION
        or c["kind"] not in ("fix", "build")
        or c["base"] != c["head"]
        or r["state"]
        not in ("preview", "queued", "running", "settling", "paused", "completed")
        or r["budget"]
        or r["charged"]
        or r["reserved"]
    ):
        raise ValueError("Choose a supervised edit job based on the enrolled revision")
    supervised.current(c)
    data = None
    if r["state"] == "completed":
        result = (r["result"] or {}).get("value") or {}
        repo, _ = work.policy(project)
        if (
            result.get("status") != "verified"
            or result["branch"] != "task/" + rid + "/tested"
            or git(repo, "rev-parse", "refs/heads/" + result["branch"])
            != result["commit"]
            or result["edit_digest"] != digest(c["edits"])
            or not result["suite"]
            or not all(t["passed"] for t in result["suite"])
        ):
            raise ValueError("A current tested branch is required")
        data = dict(
            commit=result["commit"],
            tree=result["tree"],
            header=git(
                repo, "cat-file", "commit", result["commit"], binary=True
            ).decode(),
            paths=c["paths"],
            kind=c["kind"],
            edits=c["edits"],
        )
    return r, c, data


def route(rid):
    return db.get("desk-route", rid, dict(files=None, server=None, revision=0))


def assigned_access(route):
    # Legacy Desk threads were always started with read-only / never.
    prior = route.get("server")
    access = route.get("access")
    if prior:
        known = prior.get("access", "read-only")
        if access is not None and access != known:
            raise ValueError("Conflicting access records")
        access = known
    if access is not None and access not in managed.POLICIES:
        raise ValueError("Unrecognized assignment access")
    return access


async def dispatch(project, rid, change=None, *, execute=False):
    if not isinstance(rid, str) or not RUN.fullmatch(rid):
        raise ValueError("Invalid run ID")
    with copies.lock("desk-" + rid):
        row, ctx, data = await asyncio.to_thread(job, project, rid)
        old = route(rid)
        access = assigned_access(old)
        choices = managed.access_choices()
        pending = db.get("desk-pending", rid)
        if execute:
            if not pending or pending.get("state") != "waiting" or not data:
                return None
            change = pending["change"]

        async def remote(host, verb, **args):
            if host not in team.FLEET.clients:
                raise ValueError("Unknown placement host")
            payload = dict(
                verb=verb,
                rid=rid,
                project=project,
                base=ctx["base"],
                profile=ctx["profile"],
                **args,
            )
            if host == db.HOME:
                return await asyncio.to_thread(local, **payload)
            if verb == "inspect":
                return await team.request(host, "desk-copy", **payload)
            key = rid + "-" + host
            db.put(
                "desk-ticket",
                key,
                dict(hash=digest(payload), expires=time.time() + 180),
            )
            try:
                return await team.request(host, "desk-copy", **payload)
            finally:
                db.put("desk-ticket", key, None)

        async def inspect(host):
            try:
                return await asyncio.wait_for(remote(host, "inspect"), 12)
            except (ValueError, RuntimeError, OSError, TimeoutError) as exc:
                return dict(
                    host=host, ready=False, error=str(exc)[:160] or "Host unavailable"
                )

        if change is None:
            targets = await asyncio.gather(
                *(inspect(h) for h in sorted(team.FLEET.clients))
            )
            return dict(
                rid=rid,
                home=db.HOME,
                route=old,
                access=access,
                access_choices=choices,
                pending=pending,
                state=row["state"],
                targets=targets,
            )

        keys(
            change,
            ["scope", "host", "mode", "revision"],
            ["kind", "instance", "access"],
        )
        host, scope, mode = change["host"], change["scope"], change["mode"]
        files = scope in ("files", "both")
        server = scope in ("server", "both")
        if old["revision"] != change["revision"]:
            raise ValueError("Placement changed. Refresh the job.")
        if mode == "cancel" and not execute:
            db.put("desk-pending", rid, None)
            return dict(message="Pending move cleared")
        if pending and pending.get("state") == "waiting" and not execute:
            raise ValueError("A placement is already queued")
        detach = mode == "detach" and scope == "server" and old["server"]
        if not detach and (
            not (files or server)
            or mode
            not in (
                ("copy", "keep", "clean")
                if scope == "files"
                else ("keep", "clean")
                if files
                else ("keep",)
            )
        ):
            raise ValueError("Choose copy, move and keep, or move and clean up")
        if host not in team.FLEET.clients:
            raise ValueError("Choose an enrolled host")
        if files and old["files"] and host == old["files"]["host"] and not server:
            raise ValueError("That is already the active directory")
        if "access" in change and (not server or detach):
            raise ValueError("Only a first app-server assignment can select access")
        if server and not detach:
            requested = change.get(
                "access", access or ("read-only" if execute else choices[-1])
            )
            if access is not None and requested != access:
                raise ValueError("Keep the original job access when moving servers")
            access = requested
            change = dict(change, access=access)
        if not detach:
            target = await remote(host, "inspect")
            if server and (
                access not in choices or access not in target.get("access_choices", [])
            ):
                raise ValueError(
                    "The destination cannot preserve this job's access. Original kept."
                )
            if server and not any(
                x["kind"] == change.get("kind")
                and x["instance"] == change.get("instance")
                and x["state"] == "active"
                for x in target["managed"]
            ):
                raise ValueError("Start a dedicated server on this machine first")
        if data is None:
            db.put(
                "desk-pending",
                rid,
                dict(project=project, change=change, state="waiting"),
            )
            return dict(
                message="Placement saved. It will run once this job passes its checks.",
                waiting=True,
            )

        async def seat(which, verb, workspace=None):
            return await remote(
                which["host"],
                verb,
                kind=which["kind"],
                instance=which["instance"],
                workspace=workspace,
                access=access,
                expected=which.get("thread") if verb != "bind" else None,
            )

        source = old["files"]
        prior = old["server"]
        if prior:
            status = await seat(prior, "idle")
            if status.get("state") == "retired" and not server and mode != "copy":
                raise ValueError(
                    "Previous app server retired. Release its assignment or choose a new server."
                )
        if source and files:
            await remote(source["host"], "check", commit=data["commit"])
        new = dict(old, revision=old["revision"] + 1, updated=time.time())
        if access is not None:
            new["access"] = access
        release = False
        if files:
            if mode == "keep" and not source and host != db.HOME:
                # Preserve a recallable home replica. The canonical repository is never a cleanup target.
                await remote(db.HOME, "prepare", data=data, pin=False)
            dest = await remote(host, "prepare", data=data, pin=mode != "copy")
            if mode != "copy":
                new["files"] = dict(dest, host=host)
                release = source and source["host"] != host
        selected = None if detach else (change if server else prior)
        if selected and mode != "copy":
            workspace = new["files"] or dict(
                host=db.HOME, branch="task/" + rid + "/tested", commit=data["commit"]
            )
            new["server"] = await seat(selected, "bind", workspace)
            if new["server"].get("access") != access:
                raise ValueError("Destination did not verify the original permissions")
        if detach:
            new["server"] = None
        if (await asyncio.to_thread(job, project, rid))[2] != data:
            raise ValueError("Tested job changed. Original kept.")
        db.put("desk-route", rid, new)
        db.put("desk-pending", rid, None)
        warnings = []
        if prior and (
            not new["server"]
            or (prior["host"], prior["kind"])
            != (new["server"]["host"], new["server"]["kind"])
        ):
            try:
                await seat(prior, "detach")
            except (ValueError, RuntimeError, OSError, TimeoutError):
                warnings.append("The old server could not release its seat.")
        if release:
            try:
                await remote(
                    source["host"],
                    "release",
                    commit=data["commit"],
                    clean=mode == "clean",
                )
            except (ValueError, RuntimeError, OSError, TimeoutError):
                warnings.append("Former copy retained. Check its activity and files.")
        message = (
            "Copy verified"
            if mode == "copy"
            else "Server detached"
            if detach
            else "Placement verified"
        )
        if mode == "clean" and not release:
            message += ". The original repository is protected"
        if release and mode == "clean" and not warnings:
            message += ". Former copy removed"
        return dict(route=new, message=message, warnings=warnings, new_cc=0)


async def maintenance():
    for rid, item in db.all_items("desk-pending").items():
        if not item or item["state"] != "waiting":
            continue
        try:
            with Journal(api.directory()) as j:
                state = j.run(rid)["state"]
            if state in ("preview", "queued", "running", "settling", "paused"):
                continue
            if state != "completed":
                raise ValueError("Job did not pass. No placement made.")
            await dispatch(item["project"], rid, execute=True)
        except Exception as exc:  # noqa: BLE001 - an individual placement must not stop the home service
            if db.get("desk-pending", rid) == item:
                db.put(
                    "desk-pending",
                    rid,
                    dict(
                        item,
                        state="blocked",
                        reason=str(exc)[:180]
                        if isinstance(exc, ValueError)
                        else "Placement failed. Inspect the original and destination.",
                    ),
                )
    if db.all_items("desk-copy"):
        try:
            with copies.lock("desk-local"):
                await asyncio.to_thread(copies.collect)
        except (ValueError, OSError):
            pass
