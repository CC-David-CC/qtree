"""Optional Codex stdio adapter. No tools for approval, shell, Git, keys or transcripts."""

import asyncio
import json
import os
import sys

import team
import team_store as db

TOOLS = {
    "qtree_preview": (
        (
            "Prepare a read-only Qwen investigation. Human approval in qtree required. "
            "Include only the approved brief and optional excerpt."
        ),
        ["brief"],
        ["excerpt"],
    ),
    "qtree_status": (
        "Read progress and settled CC for one MCP investigation.",
        ["run"],
        [],
    ),
    "qtree_result": (
        "Read only the approved findings and answer for an MCP investigation.",
        ["run"],
        [],
    ),
}


def map_scope():
    project = os.environ.get("QTREE_MAP_PROJECT")
    rid = os.environ.get("QTREE_MAP_RUN")
    return (project, rid) if project and rid else None


def tools():
    exposed = dict(TOOLS)
    if map_scope():
        exposed["qtree_map"] = (
            "Read a bounded batch from the selected project map",
            ["queries"],
            [],
        )
    return [
        {
            "name": name,
            "description": text,
            "inputSchema": {
                "type": "object",
                "additionalProperties": False,
                "required": required,
                "properties": {k: {"type": "string"} for k in required + optional},
            },
        }
        for name, (text, required, optional) in exposed.items()
    ]


async def call(name, args):
    if name == "qtree_map" and map_scope():
        from qtree_code.service import request
        from qtree_harness.registry import keys, strict_json

        keys(args, ["queries"])
        project, rid = map_scope()
        return await request(
            project, "code-batch", rid=rid, params=strict_json(args["queries"])
        )
    if name not in TOOLS:
        raise ValueError("Unknown tool")
    _, required, optional = TOOLS[name]
    if (
        not isinstance(args, dict)
        or not set(required) <= args.keys() <= set(required + optional)
        or any(not isinstance(t, str) for t in args.values())
    ):
        raise ValueError("Invalid arguments")
    if name == "qtree_preview":
        row = await team.preview(
            question=args["brief"],
            excerpt=args.get("excerpt", ""),
            source="mcp",
            lead="openai",
        )
        return {
            "run": row["id"],
            "state": "preview",
            "message": "Review and approve outside Codex with qtree result "
            + row["id"],
        }
    row = db.read(args["run"])
    if row["spec"]["source"] != "mcp" or row["spec"]["lead"] != "openai":
        raise ValueError("Choose an MCP investigation")
    result = {"run": row["id"], "state": row["state"], "settled_cc": row["cc"]}
    if name == "qtree_result" and row["state"] == "completed":
        work = row["work"]
        result.update(
            answer=work["answer"], basis=work["basis"], findings=work["evidence"]
        )
    return result


async def handle(packet):
    if not isinstance(packet, dict) or packet.get("jsonrpc") != "2.0":
        return {
            "jsonrpc": "2.0",
            "id": None,
            "error": {"code": -32600, "message": "Invalid request"},
        }
    if "id" not in packet:
        return
    reply = {"jsonrpc": "2.0", "id": packet["id"]}
    method = packet.get("method")
    params = packet.get("params", {})
    if method == "initialize":
        version = params.get("protocolVersion")
        if version not in ("2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25"):
            version = "2025-06-18"
        reply["result"] = {
            "protocolVersion": version,
            "capabilities": {"tools": {}},
            "serverInfo": {"name": "qtree", "version": "1.0"},
        }
    elif method == "ping":
        reply["result"] = {}
    elif method == "tools/list":
        reply["result"] = {"tools": tools()}
    elif method == "tools/call":
        try:
            data = await call(params["name"], params.get("arguments", {}))
            reply["result"] = {"content": [{"type": "text", "text": json.dumps(data)}]}
        except Exception as exc:  # noqa: BLE001 - return tool errors without ending the session.
            reply["result"] = {
                "isError": True,
                "content": [{"type": "text", "text": str(exc)[:240]}],
            }
    else:
        reply["error"] = {"code": -32601, "message": "Method not found"}
    return reply


def serve():
    for line in sys.stdin:
        try:
            reply = asyncio.run(handle(json.loads(line)))
        except (ValueError, AttributeError, TypeError):
            reply = {
                "jsonrpc": "2.0",
                "id": None,
                "error": {"code": -32700, "message": "Parse error"},
            }
        if reply:
            print(json.dumps(reply), flush=True)
