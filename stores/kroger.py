"""Kroger's public API: find stores near a zip code and look up products there.

Kroger runs Fred Meyer, QFC, Ralphs and others, so one API covers them all.
It needs a free app key from https://developer.kroger.com (client ID and
secret, kept in .env). Only the standard library is used (urllib).

Paths were checked against the live API: /connect/oauth2/token, /locations,
/products, /cart/add (PUT) and /connect/oauth2/authorize. Prices, aisles and
stock only come back when a store is given.

Two kinds of login:
- The app's own token (client credentials) for stores and products.
- A shopper's token, after they log in to their own Kroger account and allow
  Grocery Bot ("authorization code"), to add things to *their* cart. The API
  can add to a cart but can't check out: the shopper pays in the Kroger app.
"""

import base64
import json
import logging
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable

from dataclasses import dataclass

from core.errors import StoreError
from core.store import StoreLocation, StoreProduct, location_from_json, product_from_json

log = logging.getLogger(__name__)

CACHE_SECONDS = 10 * 60  # the same search within 10 minutes reuses the answer
CART_SCOPE = "cart.basic:write"  # add to a shopper's cart (and nothing else: no orders, no payment info)


@dataclass(frozen=True)
class ShopperLogin:
    """A shopper's Kroger login. The refresh token lasts for months and is saved (in the git-ignored
    database); the access token lasts about 30 minutes and is only kept in memory."""

    access_token: str
    refresh_token: str
    expires_at: float  # on the client's clock


class ShopperLoginExpired(StoreError):
    """The shopper's Kroger login can't be used any more (they need to log in again)."""


class KrogerClient:
    def __init__(
        self,
        client_id: str,
        client_secret: str,
        base_url: str = "https://api.kroger.com/v1",
        timeout_seconds: float = 10.0,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._client_id = client_id
        self._client_secret = client_secret  # never logged or shown
        self.base_url = base_url.rstrip("/")
        self.timeout_seconds = timeout_seconds
        self._clock = clock
        self._token: str | None = None
        self._token_expires = 0.0
        self._token_lock = threading.Lock()  # several lookups at once share one login
        self._cache: dict[tuple, tuple[float, list]] = {}

    # --- What the bot uses ---

    def find_stores(self, zip_code: str, chain: str | None = None, limit: int = 5) -> list[StoreLocation]:
        """Stores near a zip code; chain like 'FRED' or 'QFC' keeps only that chain."""
        data = self._get("/locations", {"filter.zipCode.near": zip_code, "filter.radiusInMiles": "15",
                                        "filter.limit": "50" if chain else str(limit)})
        stores = [store for item in _results(data) if (store := location_from_json(item))]
        if chain:
            stores = [store for store in stores if chain in store.chain.upper() or chain in store.name.upper()]
        return stores[:limit]

    def search(self, term: str, location_id: str | None = None, limit: int = 10) -> list[StoreProduct]:
        """Products matching a search, with price, aisle and stock at location_id."""
        term = " ".join(term.split())[:100]
        if len(term) < 3:
            raise StoreError("Search with at least 3 letters, like `eggs`.")  # Kroger's minimum
        key = (term.lower(), location_id, limit)
        cached = self._cache.get(key)
        if cached and self._clock() - cached[0] < CACHE_SECONDS:
            return cached[1]
        params = {"filter.term": term, "filter.limit": str(limit)}
        if location_id:
            params["filter.locationId"] = location_id
        data = self._get("/products", params)
        products = [product for item in _results(data) if (product := product_from_json(item))]
        self._cache[key] = (self._clock(), products)
        return products

    # --- A shopper's cart ---

    def login_url(self, redirect_uri: str, state: str) -> str:
        """Where a shopper logs in to Kroger and allows Grocery Bot to add to their cart.
        `state` is a one-time random code that ties the reply to the person who asked."""
        query = urllib.parse.urlencode({"scope": CART_SCOPE, "response_type": "code", "client_id": self._client_id,
                                        "redirect_uri": redirect_uri, "state": state})
        return f"{self.base_url}/connect/oauth2/authorize?{query}"

    def finish_login(self, code: str, redirect_uri: str) -> ShopperLogin:
        """Swap the code from Kroger's redirect for the shopper's tokens. A code works once, for a few minutes."""
        return self._shopper_tokens({"grant_type": "authorization_code", "code": code, "redirect_uri": redirect_uri})

    def refresh_login(self, refresh_token: str) -> ShopperLogin:
        """A fresh access token from the saved refresh token (Kroger may hand out a new refresh token too)."""
        login = self._shopper_tokens({"grant_type": "refresh_token", "refresh_token": refresh_token})
        return login if login.refresh_token else ShopperLogin(login.access_token, refresh_token, login.expires_at)

    def add_to_cart(self, access_token: str, lines: list[tuple[str, int]], modality: str = "PICKUP") -> None:
        """Put (UPC, quantity) lines into the shopper's Kroger cart. Kroger answers 204 with no body."""
        if not lines:
            return
        body = json.dumps({"items": [{"upc": upc, "quantity": quantity, "modality": modality}
                                     for upc, quantity in lines]}).encode()
        request = urllib.request.Request(
            f"{self.base_url}/cart/add", body, method="PUT",
            headers={"Authorization": f"Bearer {access_token}", "Content-Type": "application/json",
                     "Accept": "application/json"},
        )
        self._send(request, what="add to your Kroger cart", shopper=True, empty_ok=True)

    def _shopper_tokens(self, form: dict[str, str]) -> ShopperLogin:
        basic = base64.b64encode(f"{self._client_id}:{self._client_secret}".encode()).decode()
        request = urllib.request.Request(
            f"{self.base_url}/connect/oauth2/token", urllib.parse.urlencode(form).encode(),
            {"Authorization": f"Basic {basic}", "Content-Type": "application/x-www-form-urlencoded"},
        )
        reply = self._send(request, what="log in to your Kroger account", shopper=True)
        access = reply.get("access_token")
        if not isinstance(access, str) or not access:
            raise ShopperLoginExpired("Kroger didn't finish the login. Try `/kroger link` again.")
        refresh = reply.get("refresh_token")
        return ShopperLogin(access, refresh if isinstance(refresh, str) else "", self._clock() + _lifetime(reply))

    def check(self) -> str | None:
        """None if the app key works; otherwise what's wrong, for the startup log."""
        try:
            self._access_token()
        except StoreError as error:
            return str(error)
        return None

    # --- HTTP ---

    def _access_token(self) -> str:
        """Log in with the app key ('client credentials'); reuse the token until a minute before it expires.
        The lock makes lookups that start together wait for one login instead of each logging in."""
        with self._token_lock:
            if self._token and self._clock() < self._token_expires - 60:
                return self._token
            return self._log_in()

    def _log_in(self) -> str:
        basic = base64.b64encode(f"{self._client_id}:{self._client_secret}".encode()).decode()
        body = urllib.parse.urlencode({"grant_type": "client_credentials", "scope": "product.compact"}).encode()
        request = urllib.request.Request(
            f"{self.base_url}/connect/oauth2/token", body,
            {"Authorization": f"Basic {basic}", "Content-Type": "application/x-www-form-urlencoded"},
        )
        reply = self._send(request, what="log in to Kroger")
        if not reply.get("access_token"):
            raise StoreError("Kroger didn't send a login token back. Try again in a bit.")
        self._token = str(reply["access_token"])
        self._token_expires = self._clock() + _lifetime(reply)
        return self._token

    def _get(self, path: str, params: dict[str, str]) -> dict:
        url = f"{self.base_url}{path}?{urllib.parse.urlencode(params)}"
        for attempt in (1, 2):
            request = urllib.request.Request(
                url, headers={"Authorization": f"Bearer {self._access_token()}", "Accept": "application/json"}
            )
            try:
                return self._send(request, what="reach Kroger")
            except _TokenExpired:
                if attempt == 2:
                    raise StoreError("Kroger keeps asking me to log in again. Try again in a bit.") from None
        raise AssertionError("unreachable")

    def _send(self, request: urllib.request.Request, what: str, shopper: bool = False, empty_ok: bool = False) -> dict:
        """One request. shopper=True: it uses a shopper's login, so a 401 or a refused code means *their*
        login ended (ShopperLoginExpired), not the app's. empty_ok: a reply with no body (204) is fine."""
        try:
            with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
                raw = response.read()
            if empty_ok and not raw.strip():
                return {}
            reply = json.loads(raw)
            if not isinstance(reply, dict):
                raise ValueError(f"expected a JSON object, got {type(reply).__name__}")
            return reply
        except urllib.error.HTTPError as error:
            log.warning("Kroger said %s for %s", error.code, request.full_url.split("?")[0])
            if shopper and (error.code == 401 or (error.code == 400 and "oauth2/token" in request.full_url)):
                # a used or old code, a refresh token Kroger ended, or a cart token that expired
                raise ShopperLoginExpired(
                    "Your Kroger login has ended (or that link was already used). Run `/kroger link` again."
                ) from None
            if shopper and error.code == 403:
                raise StoreError(
                    "Kroger didn't allow adding to the cart. Whoever runs the bot needs the Cart API turned on "
                    "for the app at developer.kroger.com."
                ) from None
            if error.code == 401 and "oauth2/token" in request.full_url:
                raise StoreError(
                    "Kroger didn't accept the app key. Check KROGER_CLIENT_ID and KROGER_CLIENT_SECRET in .env."
                ) from None
            if error.code == 401:
                with self._token_lock:
                    self._token = None  # expired early: log in again and retry once (see _get)
                raise _TokenExpired() from None
            if error.code == 429:
                raise StoreError("Kroger says I've asked too many times today. Try again tomorrow.") from None
            raise StoreError(f"Couldn't {what} (it said {error.code}). Try again in a bit.") from None
        except (OSError, ValueError) as error:  # no internet, timeout, or not JSON
            log.warning("Couldn't %s: %s", what, error)
            raise StoreError(f"Couldn't {what} right now. Try again in a bit.") from None


class _TokenExpired(Exception):
    """Kroger said 401 to a token we thought was still good."""


def _results(reply: dict) -> list:
    """The 'data' list of a reply; anything else counts as no results."""
    data = reply.get("data")
    return data if isinstance(data, list) else []


def _lifetime(reply: dict) -> float:
    """Seconds a token lasts: Kroger's expires_in, kept sensible (2 minutes to a day)."""
    try:
        return min(max(float(reply.get("expires_in", 1800)), 120.0), 86400.0)
    except (TypeError, ValueError):
        return 1800.0  # Kroger's usual 30 minutes
