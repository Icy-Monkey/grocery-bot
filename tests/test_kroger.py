"""Tests for stores/kroger.py with a tiny fake Kroger server (no internet, no real app key)."""

import base64
import json
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from core.errors import StoreError
from stores.kroger import KrogerClient

LOCATIONS = {"data": [
    {"locationId": "70100023", "chain": "FRED MEYER", "name": "Fred Meyer - Ballard",
     "address": {"addressLine1": "915 NW 45th St", "city": "Seattle", "state": "WA", "zipCode": "98107"}},
    {"locationId": "70500822", "chain": "QFC", "name": "QFC - University Village",
     "address": {"addressLine1": "2746 NE 45th St", "city": "Seattle", "state": "WA", "zipCode": "98105"}},
]}
PRODUCTS = {"data": [
    {"productId": "0001111041700", "upc": "0001111041700", "brand": "Kroger", "description": "Kroger® 2% Milk",
     "aisleLocations": [{"description": "DAIRY", "number": "12"}],
     "items": [{"size": "1 gal", "price": {"regular": 3.49, "promo": 0}, "inventory": {"stockLevel": "HIGH"}}]},
]}


class FakeKroger(BaseHTTPRequestHandler):
    requests: list = []
    token_status = 200
    api_status = 200
    api_statuses: list = []  # if set, answer GETs with these statuses in turn (then api_status)
    api_body: bytes | None = None  # if set, GETs get exactly these bytes
    token_reply: object = None  # if set, the token reply instead of a normal one

    def do_POST(self):
        body = urllib.parse.parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode())
        FakeKroger.requests.append(("POST", self.path, self.headers.get("Authorization"), body))
        reply = FakeKroger.token_reply
        if reply is None:
            reply = {"access_token": f"token-{sum(r[0] == 'POST' for r in FakeKroger.requests)}", "expires_in": 1800}
        self._send(FakeKroger.token_status, reply)

    def do_GET(self):
        path, _, query = self.path.partition("?")
        FakeKroger.requests.append(("GET", path, self.headers.get("Authorization"), urllib.parse.parse_qs(query)))
        status = FakeKroger.api_statuses.pop(0) if FakeKroger.api_statuses else FakeKroger.api_status
        if FakeKroger.api_body is not None:
            self._send_bytes(status, FakeKroger.api_body)
            return
        self._send(status, LOCATIONS if path.endswith("/locations") else PRODUCTS)

    def _send(self, status, data):
        self._send_bytes(status, json.dumps(data).encode())

    def _send_bytes(self, status, body):
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


@pytest.fixture
def kroger():
    server = HTTPServer(("127.0.0.1", 0), FakeKroger)
    threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()  # quick shutdown
    FakeKroger.requests, FakeKroger.token_status, FakeKroger.api_status = [], 200, 200
    FakeKroger.api_statuses, FakeKroger.api_body, FakeKroger.token_reply = [], None, None
    clock = Clock()
    yield KrogerClient("my-id", "my-secret", f"http://127.0.0.1:{server.server_port}/v1", clock=clock), clock
    server.shutdown()


def test_logs_in_with_the_app_key(kroger):
    client, _ = kroger
    client.search("milk", "70100023")
    method, path, auth, body = FakeKroger.requests[0]
    assert (method, path) == ("POST", "/v1/connect/oauth2/token")
    assert auth == "Basic " + base64.b64encode(b"my-id:my-secret").decode()
    assert body == {"grant_type": ["client_credentials"], "scope": ["product.compact"]}


def test_searches_products_at_a_store(kroger):
    client, _ = kroger
    [milk] = client.search("2% milk", "70100023")
    assert (milk.description, milk.price_cents, milk.aisle) == ("Kroger 2% Milk", 349, "Aisle 12")
    method, path, auth, query = FakeKroger.requests[1]
    assert (method, path, auth) == ("GET", "/v1/products", "Bearer token-1")
    assert query == {"filter.term": ["2% milk"], "filter.locationId": ["70100023"], "filter.limit": ["10"]}


def test_reuses_the_token_and_recent_searches(kroger):
    client, clock = kroger
    client.search("milk", "1")
    client.search("milk", "1")  # cached
    client.search("eggs", "1")  # new search, same token
    assert [r[1] for r in FakeKroger.requests] == ["/v1/connect/oauth2/token", "/v1/products", "/v1/products"]
    clock.now += 1800  # the token expired
    client.search("bread", "1")
    assert FakeKroger.requests[-2][1] == "/v1/connect/oauth2/token"


def test_finds_stores_of_one_chain(kroger):
    client, _ = kroger
    [qfc] = client.find_stores("98105", chain="QFC")
    assert (qfc.location_id, qfc.name) == ("70500822", "QFC - University Village")
    assert FakeKroger.requests[-1][3]["filter.zipCode.near"] == ["98105"]
    assert len(client.find_stores("98105")) == 2


def test_a_bad_app_key_says_what_to_fix_without_showing_it(kroger):
    client, _ = kroger
    FakeKroger.token_status = 401
    with pytest.raises(StoreError, match="KROGER_CLIENT_ID") as error:
        client.search("milk")
    assert "my-secret" not in str(error.value)
    assert "KROGER_CLIENT_ID" in client.check()


def test_too_many_requests(kroger):
    client, _ = kroger
    FakeKroger.api_status = 429
    with pytest.raises(StoreError, match="too many times"):
        client.search("milk")


def test_no_connection_is_a_friendly_error():
    client = KrogerClient("id", "secret", "http://127.0.0.1:9/v1", timeout_seconds=1)
    with pytest.raises(StoreError, match="Couldn't log in to Kroger"):
        client.search("milk")


def test_short_searches_are_explained(kroger):
    client, _ = kroger
    with pytest.raises(StoreError, match="at least 3 letters"):
        client.search("ox")


# --- Odd replies and timing (found by reading the code and fuzzing) ---

@pytest.mark.parametrize("body", [b"[]", b"null", b"42", b'"text"', b"not json", b"", b'{"data": null}',
                                  b'{"data": {"a": 1}}', b'{"data": ["x", 1, null, {}]}'])
def test_odd_replies_never_crash(kroger, body):
    client, _ = kroger
    FakeKroger.api_body = body
    try:
        assert client.search("milk", "1") == []  # nothing usable
    except StoreError as error:
        assert "Couldn't reach Kroger" in str(error)  # or a friendly error, never a crash


@pytest.mark.parametrize("reply", [{}, {"access_token": ""}, [], {"access_token": "t", "expires_in": "soon"},
                                   {"access_token": "t", "expires_in": -5}])
def test_odd_login_replies(kroger, reply):
    client, _ = kroger
    FakeKroger.token_reply = reply
    if isinstance(reply, dict) and reply.get("access_token"):
        assert client.search("milk", "1")[0].price_cents == 349  # a strange lifetime still works
    else:
        with pytest.raises(StoreError):
            client.search("milk", "1")


def test_an_expired_token_logs_in_again_by_itself(kroger):
    client, _ = kroger
    client.search("milk", "1")
    FakeKroger.api_statuses = [401]  # Kroger ended the token early
    assert client.search("eggs", "1")[0].price_cents == 349
    assert [r[:2] for r in FakeKroger.requests[-3:]] == [("GET", "/v1/products"), ("POST", "/v1/connect/oauth2/token"),
                                                       ("GET", "/v1/products")]
    assert FakeKroger.requests[-1][2] == "Bearer token-2"


def test_gives_up_after_logging_in_again_once(kroger):
    client, _ = kroger
    FakeKroger.api_status = 401
    with pytest.raises(StoreError, match="keeps asking me to log in"):
        client.search("milk", "1")
    assert sum(r[0] == "POST" for r in FakeKroger.requests) == 2  # no endless loop


def test_lookups_at_the_same_time_share_one_login(kroger):
    from concurrent.futures import ThreadPoolExecutor

    client, _ = kroger
    with ThreadPoolExecutor(max_workers=5) as pool:
        list(pool.map(lambda term: client.search(term, "1"), ["milk", "eggs", "bread", "rice", "salsa"]))
    assert sum(r[0] == "POST" for r in FakeKroger.requests) == 1
