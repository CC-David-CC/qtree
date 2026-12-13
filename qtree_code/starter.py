"""An optional exact edit supplied with a new project. Never grants approval."""

import team_store as db
from qtree_flow import Journal
from qtree_flow.policies import digest
from qtree_harness.registry import keys
from team_git import git

from . import index, work


def request_for(edit, base):
    return dict(
        kind="fix",
        brief=edit["title"],
        base=base,
        part=edit["path"],
        edits=[dict(path=edit["path"], old=edit["old"], new=edit["new"])],
    )


def validate(profile, files):
    from .planning import writable

    edit = profile["starter"]
    keys(edit, ["title", "path", "old", "new"])
    path = edit["path"]
    if (
        not isinstance(path, str)
        or path not in files
        or path in profile.get("test_files", [])
        or not writable(path)
        or profile.get("diagnose")
        or profile.get("install")
        or not any(
            p["path"] == path and not p.get("create") for p in profile.get("fix", [])
        )
    ):
        raise ValueError("Choose an existing approved repair target")
    for key in ("title", "old", "new"):
        value = index.clean(edit[key])
        if not value.strip() or not value.isprintable() or len(value) > 80:
            raise ValueError("Use a short, single-line starter title and replacement")
    work.apply(files[path], dict(old=edit["old"], new=edit["new"]))


def local_projects():
    return sorted(
        name
        for name, record in db.all_items("code-policy").items()
        if record["policy"].get("starter") and not db.get("frozen", name)
    )


def offer(directory, project, *, key=None):
    """Read the next step. Only an explicit, matching key may create a preview."""
    from .flow import plan

    record = db.get("code-policy", project)
    if not record or not record["policy"].get("starter"):
        if key is None:
            return None
        raise ValueError("Select a project with a registered starter edit")
    repo, conf = work.policy(project)
    edit = conf["starter"]
    base = git(repo, "rev-parse", "HEAD")
    identity = digest(["starter-v1", project, base, digest(conf)])
    with Journal(directory) as journal:
        # Two windows, or Desk and Qcodex, must converge on one preview.
        # Discarding it invalidates old buttons. A retry needs a fresh click.
        limit = (
            journal.db.execute(
                "SELECT COUNT(*) FROM runs WHERE project=? AND state IN ('cancelled','failed')",
                (project,),
            ).fetchone()[0]
            + 1
        )
        for _ in range(limit):
            rid = "wf-" + identity[:24]
            exists = journal.db.execute(
                "SELECT state FROM runs WHERE rid=? AND project=?", (rid, project)
            ).fetchone()
            if not exists or exists[0] not in ("cancelled", "failed"):
                break
            identity = digest([identity, "retry"])
        else:
            raise ValueError("Job changed. Refresh and reopen the preview.")
        if exists:
            row = journal.run(rid)
            ctx = row["scope"]["context"]
            if not (
                ctx.get("supervised")
                and ctx["profile"] == digest(conf)
                and ctx["base"] == base
                and ctx["kind"] == "fix"
                and ctx["edits"] == request_for(edit, base)["edits"]
            ):
                raise ValueError("Unrelated job. Check project history.")
    token = digest([identity, db.HOME])
    if key is not None and key != token:
        raise ValueError("The project or edit changed. Refresh and review it again.")
    if not exists:
        files = index.sources(repo, base, [edit["path"]])
        if files[edit["path"]].count(edit["old"]) != 1:
            if key is None:
                return None
            raise ValueError("The original text changed. Refresh Source.")
        if key is not None:
            plan(
                directory,
                project,
                dict(request_for(edit, base), mode="supervised"),
                rid=rid,
            )
    if key is not None:
        return rid
    return dict(
        **edit,
        key=token,
        base=base,
        project=project,
        home=db.HOME,
        state=exists[0] if exists else "ready",
        rid=rid if exists else None,
    )
