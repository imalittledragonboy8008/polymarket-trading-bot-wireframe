"""Polymarket CLOB client wrapper.

Thin async wrapper around the CLOB REST + signing endpoints. Provides:
    - Authenticated session construction (NOT YET IMPLEMENTED — see
      `_AUTH_IMPLEMENTED` flag; get/post raise NotImplementedError until
      HMAC signing is ported from copytraderv1/facade.py)
    - Typed responses (lightweight dataclasses, not full SDK models)
    - A `ping()` function for the doctor.sh connectivity check

TODO: implement retry policy (exponential backoff, retry on 5xx + 429).
Currently there is no retry — single attempt, raise on failure.

Reference: copytraderv1/src/copytrader/polymarket/facade.py — the production
client. Port that file's auth-header construction and retry logic verbatim
when filling out the request methods below; the structure here is just a
scaffold to anchor the interface.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Any

import aiohttp

_DEFAULT_BASE_URL = "https://clob.polymarket.com"


@dataclass(frozen=True)
class ClobCredentials:
    api_key: str = ""
    api_secret: str = ""
    api_passphrase: str = ""
    private_key: str = ""


class ClobClient:
    # Flip to True once HMAC signing + auth headers are ported from
    # copytraderv1/facade.py. Until then, get/post fail loud rather than
    # quietly returning 401 responses.
    _AUTH_IMPLEMENTED = False

    def __init__(
        self,
        credentials: ClobCredentials,
        base_url: str = _DEFAULT_BASE_URL,
        timeout_s: float = 10.0,
    ) -> None:
        self._creds = credentials
        self._base_url = base_url.rstrip("/")
        self._timeout = aiohttp.ClientTimeout(total=timeout_s)
        self._session: aiohttp.ClientSession | None = None

    async def __aenter__(self) -> "ClobClient":
        self._session = aiohttp.ClientSession(timeout=self._timeout)
        return self

    async def __aexit__(self, *exc: Any) -> None:
        if self._session is not None:
            await self._session.close()
            self._session = None

    async def get(self, path: str, **params: Any) -> dict:
        """Authenticated GET. TODO: port retry + signing from copytraderv1/facade.py."""
        if not self._AUTH_IMPLEMENTED:
            raise NotImplementedError(
                "ClobClient auth not yet wired — port HMAC signing from "
                "copytraderv1/facade.py before use"
            )
        assert self._session is not None, "use async with ClobClient(...)"
        url = f"{self._base_url}{path}"
        async with self._session.get(url, params=params) as resp:
            resp.raise_for_status()
            return await resp.json()

    async def post(self, path: str, body: dict) -> dict:
        """Authenticated POST. TODO: port signing from copytraderv1/facade.py."""
        if not self._AUTH_IMPLEMENTED:
            raise NotImplementedError(
                "ClobClient auth not yet wired — port HMAC signing from "
                "copytraderv1/facade.py before use"
            )
        assert self._session is not None, "use async with ClobClient(...)"
        url = f"{self._base_url}{path}"
        async with self._session.post(url, json=body) as resp:
            resp.raise_for_status()
            return await resp.json()


def ping(base_url: str = _DEFAULT_BASE_URL, timeout_s: float = 5.0) -> bool:
    """Sync connectivity check for doctor.sh.

    Probes the unauth `/time` endpoint and returns True only on HTTP 200.
    Any other status (including 401/403/404/5xx) returns False — this is a
    reachability+health probe, not a "is the server up at all" probe.

    Sync-only: must NOT be called from inside a running event loop. From
    async contexts, run the inner coroutine directly via `await _ping()`
    or use a dedicated async variant.
    """
    try:
        asyncio.get_running_loop()
    except RuntimeError:
        # No running loop — safe to use asyncio.run.
        pass
    else:
        raise RuntimeError(
            "ping() is sync-only; do not call from a running event loop. "
            "Run the probe via aiohttp directly from your async context."
        )

    async def _ping() -> bool:
        async with aiohttp.ClientSession(
            timeout=aiohttp.ClientTimeout(total=timeout_s)
        ) as s:
            async with s.get(f"{base_url}/time") as resp:
                if resp.status == 200:
                    return True
                # Be explicit: non-200 from an unauth probe is unhealthy.
                print(
                    f"[clob_client.ping] non-200 from {base_url}/time: "
                    f"status={resp.status}"
                )
                return False

    try:
        return asyncio.run(_ping())
    except (aiohttp.ClientError, asyncio.TimeoutError) as exc:
        print(f"[clob_client.ping] unreachable: {exc}")
        return False
