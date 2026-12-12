"""Find a repair site from the approved map after a registered failure. No model commands."""

import ast
import re
from collections import Counter, defaultdict

from qtree_flow import Output
from qtree_harness.registry import keys
from team_engine import safe_text

from . import index, packets


def validate(config):
    rule = config["diagnose"]
    keys(rule, ["paths"], ["checks", "fixture", "marker"])
    paths = rule["paths"]
    if (
        config.get("fix")
        or not isinstance(paths, list)
        or not paths
        or not all(
            p in config["read"]
            and p.endswith(".py")
            and not p.split("/")[-1].startswith("test_")
            for p in paths
        )
        or len(set(paths)) != len(paths)
    ):
        raise ValueError(
            "Choose distinct, approved Python sources instead of fixed repair targets"
        )
    if not config["checks"] or not (rule.get("checks") or rule.get("fixture")):
        raise ValueError("Register reproduction and integration tests")
    for k in ("fixture", "marker"):
        if k in rule and (not isinstance(rule[k], str) or not rule[k].strip()):
            raise ValueError("Expected nonempty test data")


def shortlist(ctx, m, files):
    """Rank functions by distinct complaint terms and their rarity across functions."""
    terms = list(
        dict.fromkeys(re.findall(r"[a-zA-Z][a-zA-Z0-9_]{2,}", ctx["brief"].casefold()))
    )
    ignored = set(
        "the and when run this that with have from does for how can fix without changing existing behavior sometimes always often please subsequent".split()
    )
    terms = [t[:100] for t in terms if t not in ignored][:10]
    eligible = set(ctx["paths"])
    choices = defaultdict(list)
    for s in m["symbols"]:
        if s["path"] in eligible and s["kind"] == "function" and not s["test"]:
            choices[s["path"]].append(s)
    evidence = defaultdict(lambda: defaultdict(set))
    counts = Counter()
    for term in terms:
        hits = index.query(
            ctx["project"], m, dict(kind="search", term=term, limit=100)
        )["items"]
        matched = set()
        for h in hits:
            p, n = h["path"], h["line"]
            for s in choices[p]:
                if s["line"] <= n <= s["end"]:
                    key = (p, s["line"], s["end"], s["name"])
                    evidence[key][n].add(term)
                    matched.add(key)
        counts[term] = len(matched)

    def weight(words):
        return sum(1 / counts[w] for w in sorted(words))

    def score(key):
        hits = evidence[key].values()
        return weight(set().union(*hits)) + sum(weight(words) for words in hits) * 0.25

    regions = []
    context = []
    for key in sorted(evidence, key=lambda k: (-score(k), k))[:6]:
        p, start, end, name = key
        matches = evidence[key]
        center = max(
            matches,
            key=lambda n: (
                sum(weight(words) for i, words in matches.items() if abs(n - i) <= 7),
                weight(matches[n]),
                -n,
            ),
        )
        lo, hi = max(start, center - 6), min(end, center + 9)
        lines = files[p].splitlines()
        shown = [n for n in range(lo, hi + 1) if lines[n - 1].strip()]
        regions.append(dict(path=p, start=start, end=end, function=name, shown=shown))
        context.append(
            f"ID {len(regions)} {p} {name}\n"
            + "\n".join(f"{n}|{lines[n - 1][:120]}" for n in shown)
        )
    if not regions:
        return Output(
            dict(
                status="unresolved",
                reason="No approved function matched the report. Include a project term.",
            ),
            success=False,
        )
    prompt = (
        packets.FORMAT
        + "\nReport: "
        + ctx["brief"]
        + "\nThe home reproduced the failure using the registered test. Choose one function from these search results.\n"
        + "\n".join(context)
        + "\nReturn keys id (integer ID), line (integer source line shown for that ID), cause (short string), "
        "alternative (another possible cause), change (small repair plan). Never supply commands."
    )
    return dict(regions=regions, prompt=safe_text(prompt))


def resolve(search, reply, rule):
    try:
        choice = packets.parse(reply)
        keys(choice, ["id", "line", "cause", "alternative", "change"])
        i, n = choice["id"], choice["line"]
        if type(i) != int or not 1 <= i <= len(search["regions"]):
            raise ValueError("Invalid selection")
        s = search["regions"][i - 1]
        if type(n) != int or n not in s["shown"]:
            raise ValueError("Missing citation")
        explanation = {
            k: safe_text(choice[k]) for k in ("cause", "alternative", "change")
        }
        if any(len(t) > 600 for t in explanation.values()):
            raise ValueError("Narrow the plan")
        evidence = dict(path=s["path"], function=s["function"], line=n, **explanation)
        return [
            dict(
                rule,
                path=s["path"],
                line=n,
                region=s,
                diagnosis=evidence,
                goal="Only edit the body of "
                + s["function"]
                + ". Proposed repair: "
                + explanation["change"],
            )
        ]
    except (ValueError, TypeError, RecursionError, OverflowError):
        return Output(
            dict(
                status="unresolved",
                reason="No valid repair plan linked to an approved source line.",
            ),
            success=False,
        )


def retry(part, reports):
    # The initial recommendation failed. Never show it as an instruction again.
    d = part["diagnosis"]
    failed = [r for r in reports if not r["passed"]]
    summary = f"{len(failed)} of {len(reports)} registered checks failed after the first edit."
    if any(r["reproduced"] for r in failed):
        summary += " The original failure was reproduced again."
    return dict(
        part,
        goal=summary
        + " Start independently from the original source. Only edit the body of "
        + d["function"]
        + ". Consider a different explanation and fix the root cause. An unverified alternative was "
        + d["alternative"],
    )


def check_region(text, updated, region):
    """Keep surrounding bytes and all syntax outside the selected body identical."""

    def outside(body):
        tree = ast.parse(body)
        matches = [
            x
            for x in ast.walk(tree)
            if isinstance(x, (ast.FunctionDef, ast.AsyncFunctionDef))
            and x.lineno == region["start"]
            and x.name == region["function"]
        ]
        if len(matches) != 1:
            raise ValueError("Function boundary changed")
        matches[0].body = []
        return ast.dump(tree)

    lines = text.splitlines(keepends=True)
    try:
        if (
            updated.startswith("".join(lines[: region["start"] - 1]))
            and updated.endswith("".join(lines[region["end"] :]))
            and outside(text) == outside(updated)
        ):
            return
    except (SyntaxError, RecursionError):
        pass
    raise ValueError("Keep the edit inside the selected Python function")
