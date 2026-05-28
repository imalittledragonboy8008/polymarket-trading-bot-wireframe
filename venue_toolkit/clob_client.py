"""Polymarket CLOB client wrapper.

Thin async wrapper around the CLOB REST + signing endpoints. Provides:
    - Authenticated session construction
    - Sensible default retry policy (exponential backoff, retry on 5xx + 429)
    - Typed responses (lightweight dataclasses, not full SDK models)
    - A `ping()` function for the doctor.sh connectivity check

Reference: copytraderv1/src/copytrader/polymarket/facade.py — the production
client. Port that file's auth-header construction and retry logic verbatim
when filling out the request methods below; the structure here is just a
scaffold to anchor the interface.
"""

from __future__ import annotations

import asyncio
import time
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
        """Authenticated GET. Port retry + signing from copytraderv1/facade.py."""
        assert self._session is not None, "use async with ClobClient(...)"
        url = f"{self._base_url}{path}"
        async with self._session.get(url, params=params) as resp:
            resp.raise_for_status()
            return await resp.json()

    async def post(self, path: str, body: dict) -> dict:
        """Authenticated POST. Port signing from copytraderv1/facade.py."""
        assert self._session is not None, "use async with ClobClient(...)"
        url = f"{self._base_url}{path}"
        async with self._session.post(url, json=body) as resp:
            resp.raise_for_status()
            return await resp.json()


def ping(base_url: str = _DEFAULT_BASE_URL, timeout_s: float = 5.0) -> bool:
    """Sync connectivity check for doctor.sh. Raises on failure."""

    async def _ping() -> bool:
        async with aiohttp.ClientSession(
            timeout=aiohttp.ClientTimeout(total=timeout_s)
        ) as s:
            async with s.get(f"{base_url}/") as resp:
                return resp.status < 500

    return asyncio.run(_ping())
