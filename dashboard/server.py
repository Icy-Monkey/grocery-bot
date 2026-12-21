"""A tiny web server (Python's standard library) that serves the dashboard pages.

Every request opens its own read-only database connection, so the page always
shows the bot's latest data and can never change it.
"""

import json
import logging
import re
import socketserver
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs

from dashboard import render
from dashboard.data import DashboardError, check_schema, list_groups, load_group, open_read_only

log = logging.getLogger("dashboard")

_GROUP_PAGE = re.compile(r"/group/(\d+)")
_GROUP_JSON = re.compile(r"/group/(\d+)\.json")


def make_handler(db_path: Path):
    """A request handler class bound to one database file."""

    class DashboardHandler(BaseHTTPRequestHandler):
        server_version = "GroceryDashboard/1.0"

        def do_GET(self) -> None:  # noqa: N802 (name required by BaseHTTPRequestHandler)
            path, _, query = self.path.partition("?")
            self.theme = parse_qs(query).get("theme", [None])[0]
            if path == "/health":
                return self._send(200, "ok", "text/plain")
            try:
                connection = open_read_only(db_path)
            except DashboardError as error:
                return self._send(500, render.error_page(str(error)))
            try:
                check_schema(connection)
                self._route(connection, path)
            except DashboardError as error:
                self._send(500, render.error_page(str(error)))
            except Exception:
                log.exception("Failed to render %s", path)
                self._send(500, render.error_page("Something went wrong. Check the terminal for details."))
            finally:
                connection.close()

        def _route(self, connection, path: str) -> None:
            groups = {group.id: group for group in list_groups(connection)}
            if path == "/":
                if not groups:
                    return self._send(200, render.empty_page())
                if len(groups) == 1:
                    return self._redirect(f"/group/{next(iter(groups))}")
                return self._send(200, render.group_picker(list(groups.values())))
            if match := _GROUP_JSON.fullmatch(path):
                group = groups.get(int(match.group(1)))
                if group is None:
                    return self._send(404, json.dumps({"error": "no such group"}), "application/json")
                return self._send(200, json.dumps(summary(load_group(connection, group))), "application/json")
            if match := _GROUP_PAGE.fullmatch(path):
                group = groups.get(int(match.group(1)))
                if group is None:
                    return self._send(404, render.error_page("There's no group with that number."))
                now = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M")
                return self._send(200, render.group_page(load_group(connection, group), now, self.theme))
            self._send(404, render.error_page("Page not found."))

        def _send(self, status: int, body: str, content_type: str = "text/html") -> None:
            data = body.encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", f"{content_type}; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            # Defense in depth: the page runs no scripts at all, so forbid them outright.
            self.send_header("Content-Security-Policy", "default-src 'none'; style-src 'unsafe-inline'")
            self.end_headers()
            self.wfile.write(data)

        def _redirect(self, location: str) -> None:
            self.send_response(302)
            self.send_header("Location", location)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def log_message(self, format: str, *args) -> None:  # route access logs through logging
            log.info("%s %s", self.address_string(), format % args)

    return DashboardHandler


def summary(data) -> dict:
    """Key figures as JSON-friendly values (amounts in cents)."""
    names = {pid: person.display_name for pid, person in data.people_ever.items()}
    return {
        "server_id": data.info.server_id,
        "list": [
            {"id": item.id, "name": item.name, "price_cents": item.price_cents,
             "split_among": [names.get(p, "?") for p in item.split_among]}
            for item in data.shopping.items
        ],
        "balances": [
            {"debtor": names.get(b.debtor_id, "?"), "creditor": names.get(b.creditor_id, "?"),
             "amount_cents": b.amount_cents}
            for b in data.balances.balances
        ],
        "spent_this_month_cents": data.month.stats.total_cents,
        "weekly": [{"week_start": monday.isoformat(), "cents": cents} for monday, cents in data.weekly],
        "reminder": None if data.reminder is None else {
            "weekday": data.reminder.schedule.weekday,  # 0 = Monday
            "hour": data.reminder.schedule.hour,
            "timezone": data.reminder.schedule.timezone,
        },
    }


class _QuickStartServer(ThreadingHTTPServer):
    """HTTPServer normally looks up this computer's full network name when it
    starts (socket.getfqdn). On many Macs that lookup hangs for ~30 seconds,
    and the name is never used here, so skip it."""

    def server_bind(self) -> None:
        socketserver.TCPServer.server_bind(self)
        self.server_name, self.server_port = self.server_address[:2]


def serve(db_path: Path, host: str, port: int) -> ThreadingHTTPServer:
    """Create (but don't start) the server. Port 0 picks a free port."""
    return _QuickStartServer((host, port), make_handler(db_path))
