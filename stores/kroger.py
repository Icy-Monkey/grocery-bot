"""Kroger's public API: find stores near a zip code and look up products there.

Kroger runs Fred Meyer, QFC, Ralphs and others, so one API covers them all.
It needs a free app key from https://developer.kroger.com (client ID and
secret, kept in .env). Only the standard library is used (urllib).

Paths were checked against the live API: /connect/oauth2/token, /locations,
/products. Prices, aisles and stock only come back when a store is given.
"""

import base64
import json
import logging
import time
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Callable

from core.errors import StoreError
from core.store import StoreLocation, StoreProduct, location_from_json, product_from_json

log = logging.getLogger(__name__)

CACHE_SECONDS = 10 * 60  # the same search within 10 minutes reuses the answer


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
        self._cache: dict[tuple, tuple[float, list]] = {}

    # --- What the bot uses ---

    def find_stores(self, zip_code: str, chain: str | None = None, limit: int = 5) -> list[StoreLocation]:
        """Stores near a zip code; chain like 'FRED' or 'QFC' keeps only that chain."""
        data = self._get("/locations", {"filter.zipCode.near": zip_code, "filter.radiusInMiles": "15",
                                        "filter.limit": "50" if chain else str(limit)})
        stores = [store for item in data.get("data", []) if (store := location_from_json(item))]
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
        products = [product for item in data.get("data", []) if (product := product_from_json(item))]
        self._cache[key] = (self._clock(), products)
        return products

    def check(self) -> str | None:
        """None if the app key works; otherwise what's wrong, for the startup log."""
        try:
            self._access_token()
        except StoreError as error:
            return str(error)
        return None

    # --- HTTP ---

    def _access_token(self) -> str:
        """Log in with the app key ('client credentials'); reuse the token until a minute before it expires."""
        if self._token and self._clock() < self._token_expires - 60:
            return self._token
        basic = base64.b64encode(f"{self._client_id}:{self._client_secret}".encode()).decode()
        body = urllib.parse.urlencode({"grant_type": "client_credentials", "scope": "product.compact"}).encode()
        request = urllib.request.Request(
            f"{self.base_url}/connect/oauth2/token", body,
            {"Authorization": f"Basic {basic}", "Content-Type": "application/x-www-form-urlencoded"},
        )
        reply = self._send(request, what="log in to Kroger")
        if not reply.get("access_token"):
            raise StoreError("Kroger didn't send a login token back. Try again in a bit.")
        self._token = reply["access_token"]
        self._token_expires = self._clock() + float(reply.get("expires_in", 1800))
        return self._token

    def _get(self, path: str, params: dict[str, str]) -> dict:
        url = f"{self.base_url}{path}?{urllib.parse.urlencode(params)}"
        request = urllib.request.Request(
            url, headers={"Authorization": f"Bearer {self._access_token()}", "Accept": "application/json"}
        )
        return self._send(request, what="reach Kroger")

    def _send(self, request: urllib.request.Request, what: str) -> dict:
        try:
            with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
                return json.load(response)
        except urllib.error.HTTPError as error:
            log.warning("Kroger said %s for %s", error.code, request.full_url.split("?")[0])
            if error.code == 401 and "oauth2/token" in request.full_url:
                raise StoreError(
                    "Kroger didn't accept the app key. Check KROGER_CLIENT_ID and KROGER_CLIENT_SECRET in .env."
                ) from None
            if error.code == 401:
                self._token = None  # expired early: the next call logs in again
                raise StoreError("Kroger asked me to log in again. Please try once more.") from None
            if error.code == 429:
                raise StoreError("Kroger says I've asked too many times today. Try again tomorrow.") from None
            raise StoreError(f"Couldn't {what} (it said {error.code}). Try again in a bit.") from None
        except (OSError, ValueError) as error:  # no internet, timeout, or not JSON
            log.warning("Couldn't %s: %s", what, error)
            raise StoreError(f"Couldn't {what} right now. Try again in a bit.") from None
