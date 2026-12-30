"""Connecting App to real HTTP with the standard library's http.server.

One thread per connection (so a browser's spare connections never block the
app), but a lock lets only one request at a time use the database.
"""

import logging
import socketserver
import threading
from collections.abc import Callable
from datetime import date
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

from mealplan.services.planner import Planner
from mealplan.web import pages
from mealplan.web.app import SECURITY_HEADERS, App, Request, Response, html

log = logging.getLogger(__name__)

MAX_BODY = 200_000  # bytes; the longest form (a big recipe) is well under this
MAX_FIELDS = 50


class BadRequest(Exception):
    def __init__(self, status: int, message: str) -> None:
        super().__init__(message)
        self.status = status


class AppServer(ThreadingHTTPServer):
    daemon_threads = True  # don't wait for open connections when stopping

    def __init__(self, address: tuple[str, int], app_factory: Callable[[int], App], quiet: bool = False) -> None:
        self.lock = threading.Lock()
        self.quiet = quiet
        super().__init__(address, _Handler)
        self.app = app_factory(self.server_address[1])  # knows its real port, even if 0 was asked for

    def server_bind(self) -> None:
        """What HTTPServer.server_bind does, minus looking up this computer's full
        network name (socket.getfqdn), which can hang ~30 seconds on some Macs
        and is never used here."""
        socketserver.TCPServer.server_bind(self)
        host, port = self.server_address[:2]
        self.server_name, self.server_port = host, port


class _Handler(BaseHTTPRequestHandler):
    server: AppServer
    server_version = "MealPlanner"
    sys_version = ""

    def do_GET(self) -> None:
        self._respond("GET")

    def do_POST(self) -> None:
        self._respond("POST")

    def _respond(self, method: str) -> None:
        try:
            request = self._read(method)
        except BadRequest as error:
            response = html(pages.error_page(error.status, str(error)), error.status)
        else:
            with self.server.lock:  # one request at a time touches the database
                response = self.server.app.handle(request)
        self._write(response)

    def _read(self, method: str) -> Request:
        url = urlsplit(self.path)
        query = _parse_fields(url.query)
        form: dict[str, str] = {}
        if method == "POST":
            if not self.headers.get("Content-Type", "").startswith("application/x-www-form-urlencoded"):
                raise BadRequest(415, "Forms must be sent as ordinary web forms.")
            try:
                length = int(self.headers.get("Content-Length", ""))
            except ValueError:
                raise BadRequest(411, "The form didn't say how long it is.") from None
            if not 0 <= length <= MAX_BODY:
                raise BadRequest(413, "That form is too big. Shorten the recipe and try again.")
            try:
                form = _parse_fields(self.rfile.read(length).decode("utf-8"))
            except UnicodeDecodeError:
                raise BadRequest(400, "The form had characters that aren't valid text.") from None
        headers = {name.lower(): value for name, value in self.headers.items()}
        return Request(method, url.path, query, form, headers)

    def _write(self, response: Response) -> None:
        body = response.body.encode("utf-8")
        self.send_response(response.status)
        for name, value in {**SECURITY_HEADERS, **response.headers}.items():
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args) -> None:
        if not self.server.quiet:
            super().log_message(format, *args)


def _parse_fields(text: str) -> dict[str, str]:
    """'a=1&b=two' -> {'a': '1', 'b': 'two'} (first value wins, blanks kept)."""
    try:
        fields = parse_qs(text, keep_blank_values=True, max_num_fields=MAX_FIELDS)
    except ValueError:
        raise BadRequest(400, "That request had too many fields.") from None
    return {name: values[0] for name, values in fields.items()}


def make_server(
    planner: Planner, host: str = "127.0.0.1", port: int = 8770, quiet: bool = False,
    today: Callable[[], date] = date.today,
) -> AppServer:
    """A server for the app. Port 0 picks any free port (handy for tests).

    The planner's storage must be opened with Storage.open(path, threaded=True):
    requests run in their own threads (one at a time, thanks to the lock).
    """

    def app_for(real_port: int) -> App:
        hosts = {f"{host}:{real_port}", f"127.0.0.1:{real_port}", f"localhost:{real_port}"}
        return App(planner, allowed_hosts=hosts, today=today)

    return AppServer((host, port), app_for, quiet=quiet)
