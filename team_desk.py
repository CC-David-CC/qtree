"""Loopback project controller for Chromium. No account credentials in the browser."""

import argparse
import asyncio
import hmac
import json
import secrets
import subprocess
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import team
import team_store as db
from qtree_code import desk, managed
from qtree_harness.registry import strict_json


def server(*, agent=False, project=None):
    token = secrets.token_urlsafe(32)
    folder = Path(__file__).parent / "qtree_code"
    assets = {
        "/": ("text/html", "desk.html"),
        "/desk.js": ("text/javascript", "desk.js"),
        "/basic.js": ("text/javascript", "basic.js"),
        "/desk.css": ("text/css", "desk.css"),
    }

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def setup(self):
            super().setup()
            self.connection.settimeout(20)

        def reply(self, code, value, mime="application/json"):
            if mime == "application/json":
                value = json.dumps(value, ensure_ascii=False, allow_nan=False).encode()
            self.send_response(code)
            for k, v in {
                "Content-Type": mime + "; charset=utf-8",
                "Content-Length": str(len(value)),
                "Cache-Control": "no-store",
                "Referrer-Policy": "no-referrer",
                "X-Content-Type-Options": "nosniff",
                "Content-Security-Policy": "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src 'self' data:",
                "Cross-Origin-Resource-Policy": "same-origin",
            }.items():
                self.send_header(k, v)
            self.end_headers()
            self.wfile.write(value)

        def do_GET(self):
            if self.headers.get("Host") != host or self.path not in assets:
                return self.reply(404, {"error": "Unknown path"})
            mime, file = assets[self.path]
            self.reply(200, (folder / file).read_bytes(), mime)

        def do_POST(self):
            if (
                self.path != "/api"
                or self.headers.get("Host") != host
                or self.headers.get("Origin") != "http://" + host
                or self.headers.get_content_type() != "application/json"
                or not hmac.compare_digest(
                    self.headers.get("Authorization", "").encode(),
                    ("Bearer " + token).encode(),
                )
            ):
                return self.reply(403, {"error": "Open a new qtree desk session"})
            try:
                n = int(self.headers.get("Content-Length", "0"))
                if not 1 <= n <= 65000:
                    raise ValueError("Request size out of bounds")
                data = strict_json(self.rfile.read(n).decode())
                result = asyncio.run(desk.request(data, agent=agent))
                if data["op"] == "init" and project is not None:
                    if project not in result["projects"]:
                        raise ValueError("The requested project is no longer linked")
                    result["initialProject"] = project
            except (ValueError, RuntimeError) as exc:
                return self.reply(400, dict(error=str(exc)[:300]))
            except Exception:  # noqa: BLE001 - redact unexpected errors at the HTTP boundary
                return self.reply(
                    503,
                    dict(error="Unable to complete request. Refresh before retrying."),
                )
            self.reply(200, result)

    http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    host = f"127.0.0.1:{http.server_port}"
    return http, "http://" + host + "/#" + token


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--agent", action="store_true", help="Preview and inspect only")
    p.add_argument("--no-open", action="store_true")
    p.add_argument(
        "--project", metavar="NAME", help="Open the project workspace or team source"
    )
    p.add_argument("--hours", type=int, choices=range(1, 25), default=8)
    p.add_argument(
        "--enroll",
        metavar="PROJECT",
        help="Register this host's clean checkout for job copies",
    )
    p.add_argument("--repo", type=Path)
    p.add_argument("--profile", type=Path)
    p.add_argument(
        "--default-access",
        choices=tuple(managed.POLICIES),
        help="Set this host's default and maximum Desk thread access, then exit",
    )
    a = p.parse_args(argv)
    if a.project is not None:
        if a.default_access or a.enroll or a.repo or a.profile:
            p.error("Use --project when opening Desk")
        if a.project not in team.projects():
            p.error("Unknown project. Run qtree projects to see linked projects.")
        if a.agent and db.get("basic", a.project):
            p.error("Basic projects require an operator window.")
    if a.default_access:
        if a.agent or a.enroll or a.profile or a.repo or a.no_open:
            p.error("Use --default-access by itself in a local operator shell")
        db.put("desk-settings", "access", a.default_access)
        print(f"{db.HOME} · Desk access set to {a.default_access}")
        return
    if a.enroll or a.repo or a.profile:
        if not (a.enroll and a.repo and a.profile) or a.agent:
            p.error("Specify --enroll PROJECT --repo PATH --profile FILE together")
        from qtree_code import placement

        print(
            json.dumps(
                placement.enroll(a.enroll, a.repo, strict_json(a.profile.read_text()))
            )
        )
        return
    http, url = server(agent=a.agent, project=a.project)
    if a.no_open:
        print(url, flush=True)
    else:
        subprocess.Popen(
            ["chromium", "--app=" + url],
            stdin=-3,
            stdout=-3,
            stderr=-3,
            start_new_session=True,
        )
        print(
            "Qtree Desk is running on this machine. Keep this terminal open. "
            "Ctrl+C disconnects this Desk window.",
            flush=True,
        )
    http.timeout = 2
    end = time.monotonic() + 3600 * a.hours
    try:
        while time.monotonic() < end:
            http.handle_request()
    except KeyboardInterrupt:
        pass
    finally:
        http.server_close()


if __name__ == "__main__":
    main()
