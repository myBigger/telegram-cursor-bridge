"""Loopback HTTP admin UI (127.0.0.1) for local approval."""

import html
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, HTTPServer
from typing import TYPE_CHECKING, Dict, List

from bridge.config import Settings
from bridge.db import JobStore

if TYPE_CHECKING:
    import logging


def start_admin_server(settings: Settings, store: JobStore, log: "logging.Logger") -> HTTPServer:
    token = settings.admin_token

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt: str, *args: object) -> None:
            log.info("admin_http " + fmt, *args)

        def _check_token(self, qs: Dict[str, List[str]]) -> bool:
            got = (qs.get("token") or [""])[0]
            return got == token

        def do_GET(self) -> None:  # noqa: N802
            parsed = urllib.parse.urlparse(self.path)
            path = parsed.path or "/"
            qs = urllib.parse.parse_qs(parsed.query)

            if not self._check_token(qs):
                self.send_response(403)
                self.end_headers()
                self.wfile.write(b"Forbidden")
                return

            if path == "/approve":
                jid_s = (qs.get("id") or [""])[0]
                if not jid_s.isdigit():
                    self._html(400, "bad id")
                    return
                ok = store.approve_job(int(jid_s))
                self._html(200, "approved" if ok else "no change")
                return

            if path == "/reject":
                jid_s = (qs.get("id") or [""])[0]
                if not jid_s.isdigit():
                    self._html(400, "bad id")
                    return
                ok = store.reject_job(int(jid_s))
                self._html(200, "rejected" if ok else "no change")
                return

            if path != "/":
                self.send_response(404)
                self.end_headers()
                return

            pending = store.list_pending_approval()
            rows = []
            for j in pending:
                esc = html.escape(j.prompt[:200])
                rows.append(
                    "<tr><td>{}</td><td>{}</td><td><pre>{}</pre></td>"
                    '<td><a href="/approve?token={}&id={}">Approve</a> '
                    '<a href="/reject?token={}&id={}">Reject</a></td></tr>'.format(
                        j.id,
                        html.escape(j.mode.value),
                        esc,
                        urllib.parse.quote(token, safe=""),
                        j.id,
                        urllib.parse.quote(token, safe=""),
                        j.id,
                    )
                )
            body = (
                "<!doctype html><meta charset=utf-8><title>bridge-admin</title>"
                "<h1>待本机批准</h1><table border=1 cellpadding=6>"
                "<tr><th>id</th><th>mode</th><th>prompt</th><th>action</th></tr>"
                + "".join(rows)
                + "</table>"
            )
            self._html(200, body)

        def _html(self, code: int, body: str) -> None:
            data = body.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    srv = HTTPServer((settings.admin_bind, settings.admin_port), Handler)
    th = threading.Thread(target=srv.serve_forever, name="admin-http", daemon=True)
    th.start()
    log.info("admin http on http://%s:%s/", settings.admin_bind, settings.admin_port)
    return srv
