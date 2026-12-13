"""Trusted test selection, disposable candidates, and compare-and-create delivery."""

import contextlib
import json
import re
import tempfile
from pathlib import Path

import team_store as db
from qtree_flow.policies import digest
from qtree_harness.registry import keys
from team_git import git

from . import index, sandbox


def policy(project):
    base = db.get("project", project)
    rules = db.get("code-policy", project)
    if not base or not rules or rules["repo"] != base["repo"]:
        raise ValueError("Register a code profile on the project home")
    return base["repo"], rules["policy"]


def test_paths(result):
    if not result:
        return []
    return [
        p
        for p in result.get("files", []) + result.get("inherited", [])
        if re.fullmatch(r"test_qtree_(?:case|examples)_[0-9]+\.py", p)
    ]


def commands(value):
    if not isinstance(value, list) or any(
        not isinstance(a, list)
        or not a
        or not all(isinstance(x, str) and x and "\0" not in x for x in a)
        for a in value
    ):
        raise ValueError("Use arrays of fixed command arguments")


def register(project, config):
    base = db.get("project", project)
    if not base or db.get("frozen", project):
        raise ValueError("Select an active local project")
    keys(
        config,
        ["read", "checks"],
        [
            "install",
            "starter",
            "fix",
            "diagnose",
            "assembly",
            "automatic",
            "auto_for",
            "build_for",
            "build",
            "coverage",
            "external",
            "review",
            "history",
            "openai",
            "test_files",
            "workers",
            "max_cc",
            "per_request",
            "semantic",
        ],
    )
    for k in ("read", "test_files"):
        names = config.get(k, [])
        if (
            not isinstance(names, list)
            or any(not sandbox.path_ok(p) for p in names)
            or len(names) != len(set(names))
        ):
            raise ValueError("Choose explicit safe files")
    commands(config["checks"])
    commands(config.get("coverage", []))
    for k in ("semantic", "history", "openai"):
        if k in config and type(config[k]) != bool:
            raise ValueError("Expected a policy flag")
    for k in ("max_cc", "per_request"):
        if k in config and (type(config[k]) != int or config[k] < 1):
            raise ValueError("Use a positive CC ceiling")
    paths = config["read"]
    if not paths:
        raise ValueError("Approve project paths")
    if "install" in config:
        from . import release

        release.validate(config)
    if "automatic" in config or "auto_for" in config:
        from . import planning

        planning.validate(project, config)
    if {"assembly", "build_for", "automatic", "auto_for"}.intersection(config):
        from . import assembly

        assembly.validate(project, config)
    if "diagnose" in config:
        from . import diagnose

        diagnose.validate(config)
        commands(config["diagnose"].get("checks", []))
    for mode in ("fix", "build"):
        parts = config.get(mode, [])
        if len(parts) > 16 or len({p["path"] for p in parts}) != len(parts):
            raise ValueError("Use at most 16 independent parts")
        for part in parts:
            keys(
                part,
                ["path", "goal"],
                [
                    "checks",
                    "marker",
                    "line",
                    "examples",
                    "target",
                    "documents",
                    "required",
                    "fixture",
                    "create",
                ],
            )
            if part["path"] not in paths or not isinstance(part["goal"], str):
                raise ValueError("Part outside approved read scope")
            commands(part.get("checks", []))
            if part.get("target") and not part.get("examples") and mode == "fix":
                raise ValueError(
                    "A generated regression needs an independently registered result"
                )
            if part.get("examples"):
                examples(part, part["examples"])
            if mode == "fix" and not (
                part.get("checks") or part.get("examples") or part.get("fixture")
            ):
                raise ValueError("A fix needs an independent oracle")
            if mode == "build" and not (
                part.get("checks")
                or part.get("examples")
                or part.get("target")
                or part.get("documents")
            ):
                raise ValueError("Feature needs acceptance checks")
            if part.get("create") and mode != "build":
                raise ValueError("Only features can add files")
            if part.get("marker") is not None and (
                not isinstance(part["marker"], str) or not part["marker"].strip()
            ):
                raise ValueError("Use a specific failure marker")
            if part.get("documents") and not (
                isinstance(part.get("required"), list)
                and part.get("required")
                and all(isinstance(x, str) and x.strip() for x in part["required"])
            ):
                raise ValueError("Register documentation criteria")
    if (config.get("fix") or config.get("build")) and not config["checks"]:
        raise ValueError("Register full checks")
    root = base["repo"]
    rev = git(root, "rev-parse", "HEAD")
    files = index.sources(root, rev, paths)
    if "starter" in config:
        from .starter import validate

        validate(config, files)
    db.put("code-policy", project, dict(repo=root, policy=config))
    return dict(project=project, revision=rev, profile=digest(config))


def examples(part, rows):
    target = part.get("target", "")
    if (
        not re.fullmatch(r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)+", target)
        or not isinstance(rows, list)
        or not 1 <= len(rows) <= 16
    ):
        raise ValueError("Expected a Python target and 1–16 examples")
    for x in rows:
        keys(x, ["args", "expected"], ["kwargs"])
        if (
            not isinstance(x["args"], list)
            or not isinstance(x.get("kwargs", {}), dict)
            or len(json.dumps(x)) > 1600
        ):
            raise ValueError("Expected JSON arguments and result")
    return rows


def frozen(parts):
    """Only data goes into the generated assertions. The controller owns all test code."""
    tests = {}
    for i, p in enumerate(parts):
        if p.get("fixture"):
            tests[f"test_qtree_case_{i}.py"] = p["fixture"]
        if p.get("examples"):
            rows = examples(p, p["examples"])
            module, fn = p["target"].rsplit(".", 1)
            lines = [
                "import unittest",
                f"from {module} import {fn}",
                "",
                "class Acceptance(unittest.TestCase):",
            ]
            for n, x in enumerate(rows):
                lines.extend(
                    [
                        f"    def test_case_{n}(self):",
                        f"        actual = {fn}(*{x['args']!r}, **{x.get('kwargs', {})!r})",
                        f"        self.assertIs(type(actual), type({x['expected']!r}))",
                        f"        self.assertEqual(actual, {x['expected']!r})",
                    ]
                )
            tests[f"test_qtree_examples_{i}.py"] = "\n".join(lines) + "\n"
    return tests


def checks(part, i):
    result = list(part.get("checks", []))
    for tag, field in (("case", "fixture"), ("examples", "examples")):
        if part.get(field):
            result.append(["python3", "-m", "unittest", "-q", f"test_qtree_{tag}_{i}"])
    return result


def material(ctx, parts, changes=None):
    repo, conf = policy(ctx["project"])
    if digest(conf) != ctx["profile"] or db.get("frozen", ctx["project"]):
        raise ValueError("Project policy changed")
    files = index.sources(
        repo,
        ctx["base"],
        sorted(
            set(conf["read"] + conf.get("test_files", []) + ctx.get("inherited", []))
        ),
        test_only=True,
    )
    tests = frozen(parts)
    for part in parts:
        if part.get("create"):
            if part["path"] in files:
                raise ValueError("Creation would replace an existing file")
            files[part["path"]] = ""
    if (
        any(git(repo, "ls-tree", ctx["base"], "--", name) for name in tests)
        or set(tests) & set(files)
        or (changes and not set(changes) <= set(files))
    ):
        raise ValueError("Invalid fixture or target")
    return files | tests | (changes or {})


def probe(ctx, parts):
    files = material(ctx, parts)
    if ctx["kind"] == "build":
        # New examples can initially fail to import or call the new API. Existing checks must pass.
        original = {p: v for p, v in files.items() if p not in frozen(parts)}
        prior = [sandbox.check(original, a) for a in ctx["checks"]]
        return dict(
            ready=all(x["passed"] for x in prior),
            baseline=prior,
            selected=list(range(len(parts))),
        )
    baseline = []
    selected = []
    errors = []
    for i, p in enumerate(parts):
        results = [sandbox.check(files, a, p.get("marker")) for a in checks(p, i)]
        baseline.append(dict(path=p.get("path", "Registered check"), results=results))
        if any(x["reproduced"] for x in results):
            selected.append(i)
        if not results or any(not (x["passed"] or x["reproduced"]) for x in results):
            errors.append(i)
    return dict(
        ready=bool(selected) and not errors,
        baseline=baseline,
        selected=selected,
        unresolved=errors,
    )


def apply(text, change):
    keys(change, ["old", "new"])
    old, new = change["old"], change["new"]
    if (
        not isinstance(old, str)
        or not isinstance(new, str)
        or (not old and text != "")
        or text.count(old) != 1
        or old == new
    ):
        raise ValueError("Use a unique exact replacement")
    updated = index.clean(text.replace(old, new))
    if len(new.encode()) > 24000:
        raise ValueError("Replacement too large")
    return updated


@contextlib.contextmanager
def checkout(repo, base):
    with tempfile.TemporaryDirectory(dir=db.ROOT) as parent:
        area = Path(parent) / "candidate"
        git(repo, "worktree", "add", "--detach", "--quiet", str(area), base)
        try:
            yield area
        finally:
            git(repo, "worktree", "remove", "--force", str(area))


def stage(area, changes, create=()):
    for path, text in changes.items():
        target = area / path
        if (
            not sandbox.path_ok(path)
            or target.is_symlink()
            or not target.resolve().is_relative_to(area)
        ):
            raise ValueError("Unsafe worktree file")
        if not target.exists() and path not in create:
            raise ValueError("Unknown target")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(text.encode())
    git(area, "add", "--", *changes)
    if set(git(area, "diff", "--cached", "--name-only").splitlines()) != set(changes):
        raise ValueError("Unexpected staged files")
    for p, text in changes.items():
        if git(area, "show", ":" + p, binary=True) != text.encode():
            raise ValueError("Git transformed the tested bytes")


def candidate(ctx, parts, i, change):
    p = parts[i]
    path = p["path"]
    repo, _ = policy(ctx["project"])
    files = material(ctx, parts)
    text = apply(files[path], change)
    if "region" in p:
        from .diagnose import check_region

        check_region(files[path], text, p["region"])
    if p.get("documents") and not all(s in text for s in p["required"]):
        raise ValueError("Missing required documentation")
    with checkout(repo, ctx["base"]) as area:
        stage(area, {path: text}, [path] if p.get("create") else [])
        reports = [
            sandbox.check(
                files | {path: text}, a, p.get("marker") if "region" in p else None
            )
            for a in checks(p, i)
        ]
    if not all(x["passed"] for x in reports):
        return dict(
            status="rejected", part=i, reason="Regression failed", reports=reports
        )
    return dict(
        status="accepted",
        part=i,
        path=path,
        edit=change,
        sha=digest(text),
        reports=reports,
    )


def deliver(ctx, rid, parts, evidence):
    repo, conf = policy(ctx["project"])
    files = material(ctx, parts)
    changes = {}
    for v in evidence:
        i = v["part"]
        path = parts[i]["path"]
        if path != v["path"] or path in changes:
            raise ValueError("Invalid integration scope")
        changes[path] = apply(files[path], v["edit"])
        if digest(changes[path]) != v["sha"]:
            raise ValueError("Proposal changed")
    if not changes:
        raise ValueError("No verified change")
    fixtures = frozen(parts)
    branch = "task/" + rid + "/tested"
    with checkout(repo, ctx["base"]) as area:
        stage(
            area,
            changes | fixtures,
            list(fixtures) + [p["path"] for p in parts if p.get("create")],
        )
        combined = files | changes
        per_part = [
            dict(
                path=p["path"],
                reports=[sandbox.check(combined, a) for a in checks(p, i)],
            )
            for i, p in enumerate(parts)
        ]
        suite = [sandbox.check(combined, a) for a in ctx["checks"]]
        report = dict(suite=suite, requirements=per_part)
        if not suite or not all(
            x["passed"] for x in suite + [x for row in per_part for x in row["reports"]]
        ):
            return dict(status="rejected", reason="Integration check failed", **report)
        if (
            git(repo, "rev-parse", "HEAD") != ctx["head"]
            or digest(policy(ctx["project"])[1]) != ctx["profile"]
            or db.get("frozen", ctx["project"])
        ):
            raise ValueError("Home changed")
        tree = git(area, "write-tree")
        ref = "refs/heads/" + branch
        existing = git(repo, "for-each-ref", "--format=%(objectname)", ref)
        if existing:
            sha = existing
        else:
            sha = git(
                area,
                "commit-tree",
                tree,
                "-p",
                ctx["base"],
                "-m",
                "Tested " + ctx["kind"] + " for " + rid,
            )
            git(repo, "update-ref", ref, sha, "0" * len(sha))
        if (
            git(repo, "rev-parse", sha + "^{tree}") != tree
            or git(repo, "show", "-s", "--format=%P", sha) != ctx["base"]
            or git(repo, "rev-parse", ref) != sha
        ):
            raise ValueError("Existing branch differs from tested tree")
    coverage = []
    try:
        coverage = index.measure(combined, conf.get("coverage", []))
    except (OSError, ValueError):
        coverage = [dict(proof="unresolved", hits={})]
    return dict(
        status="verified",
        base=ctx["base"],
        branch=branch,
        commit=sha,
        tree=tree,
        files=sorted(changes | fixtures),
        inherited=ctx.get("inherited", []),
        published=False,
        coverage=coverage,
        **report,
    )
