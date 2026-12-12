"""Run inside bwrap. Derive executed lines only from a successful instrumented command."""

import json
import os
import subprocess
import sys
from pathlib import Path


def run(*args, **env):
    return subprocess.check_output(
        args, stderr=subprocess.DEVNULL, timeout=80, env={**os.environ, **env}
    )


def measure(mode, args):
    if mode == "python":
        run("python3", "-m", "coverage", "run", "--data-file=/tmp/cov", *args)
        doc = json.loads(
            run("python3", "-m", "coverage", "json", "--data-file=/tmp/cov", "-o", "-")
        )
        return {p: v["executed_lines"] for p, v in doc["files"].items()}
    if mode == "v8":
        run("node", *args, NODE_V8_COVERAGE="/tmp/v8")
        out = {}
        for entry in Path("/tmp/v8").glob("*.json"):
            for script in json.loads(entry.read_text())["result"]:
                if not script["url"].startswith("file:///work/"):
                    continue
                path = script["url"][13:]
                ranges = [r for f in script["functions"] for r in f["ranges"]]
                ranges.sort(key=lambda r: r["endOffset"] - r["startOffset"])
                start = 0
                for line, text in enumerate(Path(path).read_text().splitlines(True), 1):
                    index = start + len(text) - len(text.lstrip())
                    start += len(text.encode("utf-16-le")) // 2
                    if not text.strip() or text.lstrip().startswith(("//", "/*", "*")):
                        continue
                    record = next(
                        (
                            r
                            for r in ranges
                            if r["startOffset"] <= index < r["endOffset"]
                        ),
                        None,
                    )
                    if record and record["count"]:
                        out.setdefault(path, []).append(line)
        return out
    tool = ""
    if mode == "rust":
        tool = "/rust/lib/rustlib/x86_64-unknown-linux-gnu/bin/"
        run("rustc", "-Clinker=gcc", "-Cinstrument-coverage", *args, "-o", "/tmp/test")
    elif mode in ("c", "cpp"):
        run(
            "clang" if mode == "c" else "clang++",
            "-fprofile-instr-generate",
            "-fcoverage-mapping",
            *args,
            "-o",
            "/tmp/test",
        )
    else:
        raise ValueError("Unsupported measurement")
    run("/tmp/test", LLVM_PROFILE_FILE="/tmp/test.profraw")
    run(
        tool + "llvm-profdata",
        "merge",
        "-sparse",
        "/tmp/test.profraw",
        "-o",
        "/tmp/test.profdata",
    )
    doc = json.loads(
        run(
            tool + "llvm-cov",
            "export",
            "/tmp/test",
            "-instr-profile=/tmp/test.profdata",
        )
    )
    output = {}
    for f in doc["data"][0]["files"]:
        hits = set()
        for s, t in zip(f["segments"], f["segments"][1:]):
            if s[2] and s[3] and not s[5]:
                hits.update(range(s[0], t[0] + int(t[1] > 1)))
        output[f["filename"].removeprefix("/work/")] = sorted(hits)
    return output


if __name__ == "__main__":
    print(json.dumps(measure(sys.argv[1], sys.argv[2:])))
