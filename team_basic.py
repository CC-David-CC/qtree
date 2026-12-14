"""Basic project controls shared by Desk, the shell and Qcodex."""

import argparse
import json
import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path

import team_store as db
from qtree_code import basic
from qtree_harness.registry import keys


def launch(name, tool):
    """Run only a fixed local UI, with the validated project as its working directory."""
    root = basic.folder(name)
    if tool not in ("qcodex", "codex", "terminal", "desk", "folder"):
        raise ValueError("Choose a local project application.")
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith(("GIT_", "QCODEX_", "CODEX_")) and k != "PWD"
    }
    env["PWD"] = str(root)
    if tool == "folder":
        cmd = ["xdg-open", str(root)]
    elif tool == "desk":
        cmd = [Path(__file__).with_name("qtree"), "desk", "--project", name]
    else:
        if not os.environ.get("DISPLAY") and not os.environ.get("WAYLAND_DISPLAY"):
            raise ValueError(
                "Open this project in a desktop session or use qtree open with --qcodex or --codex."
            )
        if shutil.which("xfce4-terminal"):
            cmd = [
                "xfce4-terminal",
                "--disable-server",
                "--working-directory=" + str(root),
            ]
        else:
            cmd = ["x-terminal-emulator"]
        if tool != "terminal":
            app = shutil.which(tool)
            if not app:
                raise ValueError(tool + " is unavailable on this machine.")
            cmd.extend(["-x" if cmd[0] == "xfce4-terminal" else "-e", app])
    try:
        child = subprocess.Popen(
            cmd,
            cwd=root,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            env=env,
            start_new_session=True,
        )
        try:
            if child.wait(timeout=0.25):
                raise ValueError(
                    "Could not open " + tool + ". Check your desktop session."
                )
        except subprocess.TimeoutExpired:
            threading.Thread(target=child.wait, daemon=True).start()
    except OSError:
        raise ValueError(
            "Could not launch the application. Open a terminal in " + str(root)
        ) from None
    return {"folder": str(root)}


def desk_action(data, agent):
    if agent:
        raise ValueError("Local projects require an operator window.")
    op = data["op"]
    name = data.get("project")
    params = data.get("params", {})
    if op == "basic-create":
        keys(params, ["name"], ["parent"])
        return basic.create(params["name"], parent=params.get("parent", ""))
    if op == "basic-launch":
        keys(params, ["tool"])
        return launch(name, params["tool"])
    if op == "basic-source":
        keys(params, ["path"])
        return basic.source(name, params["path"])
    keys(params, [])
    if op == "basic-status":
        return basic.status(name)
    if op == "basic-check":
        return basic.check(name)
    raise ValueError("Unknown project operation.")


def result_text(row):
    if not row["history"]:
        return "No test runs yet."
    item = row["history"][0]
    counts = f" • {item['passed']} of {item['ran']} passed" if "ran" in item else ""
    prefix = "Files changed since this run. Run tests again.\n" if row["stale"] else ""
    return f"{prefix}{item['state'].capitalize()}{counts}\n{item['detail'].strip()}"


def overview(row):
    count = len(row["tests"])
    return (
        f"{row['name']} on {row['home']}\n{row['folder']}\n"
        f"Branch {row['branch']} · {row['commit'][:10] or 'No commits yet'}\n"
        f"{len(row['files'])} files · {count} test file{'s' if count != 1 else ''} · {len(row['omitted'])} excluded\n"
        + result_text(row)
    )


def project_menu(data, selected):
    from team import menu, option

    a = data["action"]
    op = a["op"]
    arg = a.get("args", "").strip()
    native = data.get("project_ui") == 1
    items = db.all_items("basic")
    if op == "project" and not arg:
        options = [
            option("New project", "Start in ~/Projects", op="team-basic-name")
            if native
            else option("New project", "Enter a name", draft="/project new "),
            option(
                "Open existing project",
                "Projects on this computer",
                op="team-basic-list",
            ),
        ]
        if name := basic.here():
            options.append(
                option("Current project", name, op="team-basic-tools", args=name)
            )
        options.append(
            option("All project homes", "Includes earlier team projects", op="projects")
        )
        return menu("Projects", "New and existing projects on " + db.HOME, options)
    if op == "projects":
        return None
    if op == "project" and arg.startswith("new "):
        arg = arg[4:].strip()
        op = "team-basic-create"
        # Typed commands also use the native foreground transition.
        if native:
            return menu(
                "New project",
                f"Create ~/Projects/{arg} and start a fresh chat.",
                [option("Create project", arg, op=op, args=arg)],
            )
    if op == "team-basic-list":
        if not items:
            return {"body": "No Basic projects yet. Choose New project under /project."}
        return menu(
            "Open existing project",
            "Choose a project on " + db.HOME,
            [
                option(
                    p,
                    "Open project tools" if p == basic.here() else "Open a fresh chat",
                    op="project",
                    args=p,
                )
                for p in sorted(items)
            ],
        )
    if op == "team-basic-create":
        basic.create(arg)
        op = "team-basic-open"
    if op == "team-basic-open":
        root = basic.folder(arg)
        if native:
            return {"basic_chat": str(root)}
        return {
            "body": f"Open a new terminal and enter qtree open {arg} --qcodex\nThis conversation stays in its original folder."
        }
    if op == "team":
        if selected or not (arg := basic.here()):
            return None
    elif op == "project":
        if arg not in items:
            return None
        if arg != basic.here():
            return menu(
                arg,
                "Start a fresh chat here. Your current conversation stays separate.",
                [
                    option(
                        "Open project",
                        str(basic.folder(arg)),
                        op="team-basic-open",
                        args=arg,
                    )
                ],
            )
        db.put("selected", data["thread"], None)
    elif not op.startswith("team-basic-"):
        return None
    if arg != basic.here():
        raise ValueError(
            "The chat folder changed. Open the project again with /project."
        )
    if op == "team-basic-desk":
        launch(arg, "desk")
        return {"body": "Opening " + arg + " in Qtree Desk."}
    if op == "team-basic-check":
        return {"body": result_text(basic.check(arg))}
    row = basic.status(arg)
    if op == "team-basic-files":
        lines = [
            f["path"] + ("  " + f["change"] if f["change"] else "")
            for f in row["files"]
        ]
        return {
            "body": row["folder"]
            + "\n"
            + ("\n".join(lines[:80]) or "No files yet. Save a file in this folder.")
        }
    if op == "team-basic-result":
        return {"body": overview(row)}
    return menu(
        arg + " · " + db.HOME,
        f"Branch {row['branch']} · {len(row['files'])} files · Work in this chat or check saved files.",
        [
            option(
                "Run tests",
                "Isolated copy of saved files",
                op="team-basic-check",
                args=arg,
            ),
            option(
                "View files",
                "Include uncommitted changes",
                op="team-basic-files",
                args=arg,
            ),
            option(
                "Last result",
                "Project folder and test output",
                op="team-basic-result",
                args=arg,
            ),
            option(
                "Open in Desk",
                "Files, changes and test history",
                op="team-basic-desk",
                args=arg,
            ),
            option("Switch project", "Start a fresh conversation", op="project"),
        ],
    )


def main():
    parser = argparse.ArgumentParser(prog="qtree", description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for op, help_text in (
        ("init", "Create ~/Projects/NAME or initialize the empty current folder"),
        ("open", "Open a Basic project in Desk or start a chat in its folder"),
        ("check", "Run detected tests in isolation"),
        ("status", "Show project location and last test result"),
    ):
        cmd = sub.add_parser(op, help=help_text, description=help_text)
        cmd.add_argument("name", nargs="?")
        if op == "init":
            cmd.add_argument(
                "--parent",
                default="",
                help="Subfolder under ~/Projects for a named project",
            )
        if op == "open":
            group = cmd.add_mutually_exclusive_group()
            for tool in ("qcodex", "codex"):
                group.add_argument(
                    "--" + tool, dest="tool", action="store_const", const=tool
                )
        else:
            cmd.add_argument("--json", action="store_true")
    args = parser.parse_args()
    if args.command == "init":
        data = basic.create(
            Path.cwd().name if args.name is None else args.name,
            current=args.name is None,
            parent=args.parent,
        )
        print(
            json.dumps(data)
            if args.json
            else f"Created {data['name']} on {db.HOME}\n{data['folder']}\nOpen in Desk with qtree open {data['name']}"
        )
        return
    name = basic.here() if args.name is None else args.name
    if args.command == "open":
        program = Path(__file__).with_name("qtree")
        if name is None and not args.tool:
            os.execv(program, [str(program), "desk"])
        root = basic.folder(name)
        if args.tool:
            os.chdir(root)
            os.environ["PWD"] = str(root)
            os.execvp(args.tool, [args.tool])
        os.execv(program, [str(program), "desk", "--project", name])
    row = basic.check(name) if args.command == "check" else basic.status(name)
    print(json.dumps(row) if args.json else overview(row))
    if args.command == "check" and (
        row["stale"] or row["history"][0]["state"] != "passed"
    ):
        sys.exit(1)


if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, subprocess.TimeoutExpired) as exc:
        sys.exit(str(exc))
