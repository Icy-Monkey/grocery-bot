"""Tests over real HTTP: mealplan/web/server.py."""

import http.client
import re
import threading
from urllib.parse import urlencode

import pytest

from mealplan.services.planner import Planner
from mealplan.storage.store import Storage
from mealplan.web.server import MAX_BODY, make_server


@pytest.fixture
def planner(db_path):
    """Like the shared fixture, but opened for use from the server's threads."""
    storage = Storage.open(db_path, threaded=True)
    yield Planner(storage)
    storage.close()


@pytest.fixture
def server(planner):
    server = make_server(planner, port=0, quiet=True)  # port 0: any free port
    thread = threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.05}, daemon=True)
    thread.start()
    yield server
    server.shutdown()
    server.server_close()


def request(server, method, path, body=None, headers=None):
    connection = http.client.HTTPConnection("127.0.0.1", server.server_port, timeout=5)
    connection.request(method, path, body=body, headers=headers or {})
    response = connection.getresponse()
    data = response.read().decode("utf-8")
    connection.close()
    return response, data


def form_post(server, path, fields, **extra_headers):
    body = urlencode(fields)
    headers = {"Content-Type": "application/x-www-form-urlencoded", **extra_headers}
    return request(server, "POST", path, body, headers)


def token_from(server):
    _, page = request(server, "GET", "/pantry")
    return re.search(r'name="csrf" value="([^"]+)"', page).group(1)


def test_pages_come_with_safety_headers(server):
    response, body = request(server, "GET", "/plan")
    assert response.status == 200 and "Meal planner" in body
    assert "default-src 'none'" in response.getheader("Content-Security-Policy")
    assert response.getheader("X-Content-Type-Options") == "nosniff"
    assert response.getheader("Cache-Control") == "no-store"


def test_redirects_are_not_followed_automatically(server):
    response, _ = request(server, "GET", "/")
    assert (response.status, response.getheader("Location")) == (303, "/plan")


def test_a_real_form_round_trip(server, planner):
    token = token_from(server)
    response, _ = form_post(server, "/pantry", {"csrf": token, "name": "Rice"})
    assert response.status == 303
    assert "rice" in planner.pantry()


def test_wrong_host_header_is_refused(server):
    response, _ = request(server, "GET", "/plan", headers={"Host": "attacker.example"})
    assert response.status == 400


def test_upload_limits(server):
    token = token_from(server)
    response, _ = request(server, "POST", "/pantry", body="name=rice", headers={"Content-Type": "text/plain"})
    assert response.status == 415
    response, _ = request(
        server, "POST", "/pantry", body="x",
        headers={"Content-Type": "application/x-www-form-urlencoded", "Content-Length": str(MAX_BODY + 1)},
    )
    assert response.status == 413
    many = {f"field{n}": "x" for n in range(60)}
    response, _ = form_post(server, "/pantry", {"csrf": token, **many})
    assert response.status == 400


def test_invalid_utf8_is_a_clean_400(server):
    response, _ = request(
        server, "POST", "/pantry", body=b"name=%FF\xff",
        headers={"Content-Type": "application/x-www-form-urlencoded"},
    )
    assert response.status in (400, 403)  # never a crash
