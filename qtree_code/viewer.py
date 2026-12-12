"""Serve one project and pinned revision on the initiating Surface for 15 minutes."""

import asyncio
import json
import secrets
import subprocess
import sys
import time
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from .service import query


def start(project, rid=None):
    args = [
        sys.executable,
        str(Path(__file__).resolve().parent.parent / "team_code.py"),
        "--project",
        project,
        "view",
    ]
    if rid:
        args += ["--run", rid]
    child = subprocess.Popen(
        args, stdin=-3, stdout=-1, stderr=-3, start_new_session=True, text=True
    )
    url = child.stdout.readline().strip()
    child.stdout.close()
    if not url.startswith("http://127.0.0.1:"):
        raise ValueError("Viewer unavailable. Check the selected map")
    return url


def server(project, rid, graph):
    token = secrets.token_urlsafe(32)
    template = Path(__file__).with_name("viewer.html").read_bytes()

    class Browser(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def setup(self):
            super().setup()
            self.connection.settimeout(12)

        def reply(self, data, mime):
            self.send_response(200)
            self.send_header("Content-Type", mime + "; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("Referrer-Policy", "no-referrer")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header(
                "Content-Security-Policy",
                "default-src 'none'; frame-ancestors 'none'; base-uri 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'",
            )
            self.end_headers()
            self.wfile.write(data)

        def do_GET(self):
            if self.path != "/" or self.headers.get("Host") != host:
                return self.send_error(404)
            self.reply(template, "text/html")

        def do_POST(self):
            if (
                self.path != "/read"
                or self.headers.get("Host") != host
                or self.headers.get("Origin") != "http://" + host
                or not secrets.compare_digest(
                    self.headers.get("Authorization", ""), "Bearer " + token
                )
            ):
                return self.send_error(403)
            try:
                size = int(self.headers.get("Content-Length", 0))
                if not 1 <= size <= 3000:
                    raise ValueError
                data = json.loads(self.rfile.read(size))
                if data == {}:
                    value = dict(graph, project=project)
                elif data.get("kind") in ("source", "search"):
                    value = asyncio.run(query(project, rid=rid, **data))
                    if value["revision"] != graph["revision"]:
                        raise ValueError
                else:
                    raise ValueError
                self.reply(json.dumps(value).encode(), "application/json")
            except (ValueError, KeyError, TypeError, AttributeError, OSError):
                self.send_error(400)

    http = ThreadingHTTPServer(("127.0.0.1", 0), Browser)
    host = f"127.0.0.1:{http.server_port}"
    return http, "http://" + host + "/#" + token


def serve(project, rid=None, no_open=False):
    graph = asyncio.run(query(project, "viewer", rid=rid))
    http, url = server(project, rid, graph)
    with http:
        print(url, flush=True)
        if not no_open:
            webbrowser.open(url, new=2)
        deadline = time.monotonic() + 900
        http.timeout = 1
        while time.monotonic() < deadline:
            http.handle_request()
