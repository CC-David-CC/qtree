"""Runs only inside the isolated analysis filesystem. JSON on stdout."""

import json
import subprocess
import sys
import time
from pathlib import Path
from urllib.parse import unquote, urlparse

sys.path[:0] = ["/controller", "/tools/venv/lib/python3.14/site-packages"]
from syntax import language, parse


def command(*args):
    result = subprocess.run(args, check=False, stdout=-1, stderr=-1, timeout=50)
    if result.returncode:
        raise ValueError(f"{args[0]} exited {result.returncode}")
    return json.loads(result.stdout)


def clang(path):
    cpp = language(path) == "cpp"
    tree = command(
        "clang++" if cpp else "clang",
        "-fsyntax-only",
        "-Xclang",
        "-ast-dump=json",
        path,
    )
    ids = {}
    refs = []
    source = Path(path).read_bytes()

    def visit(n, file):
        loc = n.get("loc", {})
        file = loc.get("file", file)
        if n.get("name") and file == path and loc.get("line"):
            ids[n["id"]] = (path, loc["line"])
        pos = n.get("range", {}).get("end", {})
        if file == path and "offset" in pos and "includedFrom" not in pos:
            target = n.get("referencedDecl", {}).get("id") or n.get(
                "referencedMemberDecl"
            )
            if target in ids:
                start = source[: pos["offset"]]
                refs.append(
                    [
                        path,
                        start.count(b"\n") + 1,
                        source[len(start) : len(start) + pos.get("tokLen", 0)].decode(),
                        *ids[target],
                        n.get("type", {}).get("qualType", ""),
                        len(start.split(b"\n")[-1]),
                    ]
                )
        for c in n.get("inner", []):
            visit(c, file)

    visit(tree, path)
    return refs


def lsp(paths, lang):
    rust = lang == "rust"
    if rust and not Path("Cargo.toml").exists():
        root = next((p for p in paths if p.endswith(("lib.rs", "main.rs"))), paths[0])
        Path("rust-project.json").write_text(
            json.dumps(
                {
                    "sysroot": "/rust",
                    "crates": [
                        {"root_module": root, "edition": "2021", "deps": [], "cfg": []}
                    ],
                }
            )
        )
    config = (
        {
            "cargo": {"buildScripts": {"enable": False}, "offline": True},
            "procMacro": {"enable": False},
            "checkOnSave": False,
            "numThreads": 2,
        }
        if rust
        else {"python": {"analysis": {"autoSearchPaths": False}}}
    )
    proc = subprocess.Popen(
        ["rust-analyzer"]
        if rust
        else ["node", "/tools/node_modules/pyright/langserver.index.js", "--stdio"],
        stdin=-1,
        stdout=-1,
        stderr=-3,
    )

    def send(**packet):
        raw = json.dumps(dict(jsonrpc="2.0", **packet)).encode()
        proc.stdin.write((f"Content-Length: {len(raw)}\r\n\r\n").encode() + raw)
        proc.stdin.flush()

    def request(i, method, params):
        send(id=i, method=method, params=params)
        for _ in range(1024):
            headers = {}
            while True:
                line = proc.stdout.readline()
                if not line:
                    raise ValueError("language service stopped")
                if not line.strip():
                    break
                k, v = line.decode().split(":", 1)
                headers[k.lower()] = v.strip()
            size = int(headers["content-length"])
            if size > 2**22:
                raise ValueError("LSP reply limit")
            m = json.loads(proc.stdout.read(size))
            if "method" in m and "id" in m:
                send(
                    id=m["id"],
                    result=[config for x in m["params"]["items"]]
                    if m["method"] == "workspace/configuration"
                    else None,
                )
            elif m.get("id") == i:
                return m.get("result")
        raise ValueError("LSP message limit")

    try:
        request(
            1,
            "initialize",
            dict(
                processId=None,
                rootUri="file:///work",
                capabilities={},
                workspaceFolders=[dict(uri="file:///work", name="project")],
                initializationOptions=config,
            ),
        )
        send(method="initialized", params={})
        targets = []
        for p in paths:
            text = Path(p).read_text()
            lines = text.splitlines()
            uri = Path(p).absolute().as_uri()
            send(
                method="textDocument/didOpen",
                params=dict(
                    textDocument=dict(uri=uri, languageId=lang, version=1, text=text)
                ),
            )
            refs = parse(p, text)["refs"]
            for r in sorted(refs, key=lambda x: x["kind"] != "calls"):
                ln = r["line"]
                col = r["column"]
                prefix = lines[ln - 1].encode()[:col].decode(errors="ignore")
                targets.append(
                    (p, uri, ln, len(prefix.encode("utf-16-le")) // 2, r["name"], col)
                )
        if rust:
            for i in range(30):
                info = request(2 + i, "rust-analyzer/analyzerStatus", {})
                if (
                    info
                    and "Loaded 0 packages" not in info
                    and "No workspaces" not in info
                    and i >= 3
                ):
                    break
                time.sleep(0.12)
        facts = []
        seen = set()
        for p, uri, line, col, name, offset in targets:
            if (p, line, col) in seen:
                continue
            if len(seen) >= 512:
                break
            seen.add((p, line, col))
            pos = dict(
                textDocument=dict(uri=uri), position=dict(line=line - 1, character=col)
            )
            res = request(50 + len(seen), "textDocument/definition", pos)
            if isinstance(res, dict):
                res = [res]
            if not res or len(res) != 1:
                continue
            loc = res[0]
            dest = unquote(
                urlparse(loc.get("uri", loc.get("targetUri"))).path
            ).removeprefix("/work/")
            if dest not in paths:
                continue
            target = (
                loc.get("range", loc.get("targetSelectionRange"))["start"]["line"] + 1
            )
            facts.append([p, line, name, dest, target, "", offset])
        return facts, len(targets) > 512
    finally:
        proc.kill()
        proc.wait()


def main():
    op, *paths = sys.argv[1:]
    if op == "parse":
        return {p: parse(p, Path(p).read_text()) for p in paths}
    if op in ("python", "rust"):
        return lsp(paths, op)
    if op == "typescript":
        return command("node", "/controller/typescript.js", *paths), False
    if op == "clang":
        return [f for p in paths for f in clang(p)], False
    raise ValueError("Unknown analyzer")


if __name__ == "__main__":
    print(json.dumps(main()))
