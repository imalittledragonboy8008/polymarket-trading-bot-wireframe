"""WebSocket subscription with mandatory polling fallback.

Mitigates: project_copytrader_ws_broken
    The public `ws-live-data` channel has no proxyWallet filter. Subscribing
    receives every wallet's activity, far exceeding any individual bot's
    capacity to filter client-side. Currently treated as unusable.

Workaround: skip WebSocket; poll the REST activity endpoint every N seconds
(default 15s). This is set in config as `polymarket.ws_enabled = false` and
`polymarket.polling_interval_s = 15`.

When/if Polymarket fixes the filter, set `ws_enabled = true` to use WS path.
For now, `subscribe()` always uses polling.

Port note: copy the exact REST endpoint + auth from copytraderv1/ws_client.py.
"""

from __future__ import annotations

import asyncio
from typing import Any, AsyncIterator, Callable

import aiohttp


async def subscribe(
    proxy_wallet: str,
    poll_interval_s: float = 15.0,
    base_url: str = "https://gamma-api.polymarket.com",
) -> AsyncIterator[dict[str, Any]]:
    """Yield activity rows for the given wallet, forever.

    v0.1: polling only. WS path deliberately disabled — see module docstring.
    """
    last_seen_ts: int = 0
    async with aiohttp.ClientSession(
        timeout=aiohttp.ClientTimeout(total=30.0)
    ) as s:
        while True:
            try:
                async with s.get(
                    f"{base_url}/activity",
                    params={"user": proxy_wallet, "limit": 100},
                ) as resp:
                    resp.raise_for_status()
                    rows = await resp.json()
            except Exception:
                # Don't crash the subscriber on transient errors.
                await asyncio.sleep(poll_interval_s)
                continue

            if isinstance(rows, list):
                new_rows = [
                    r for r in rows
                    if isinstance(r, dict) and int(r.get("timestamp", 0)) > last_seen_ts
                ]
                if new_rows:
                    last_seen_ts = max(
                        int(r.get("timestamp", 0)) for r in new_rows
                    )
                for r in new_rows:
                    yield r

            await asyncio.sleep(poll_interval_s)
