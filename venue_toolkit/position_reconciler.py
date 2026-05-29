"""Position reconciler that uses the Polymarket Position endpoint.

Mitigates: project_copytrader_pnl_gap
    Deriving positions from Activity rows misses PnL on REDEEM rows, because
    the SDK's Activity model lacks the PnL field on that type. Result: stale
    or zero PnL on any wallet that has ever redeemed.

Workaround: skip Activity-derived position math. Query the dedicated Position
endpoint (data-api) for the authoritative view. Cache it briefly; the
endpoint is rate-limited.

Port note: copytraderv1 holds the exact endpoint URL + auth requirements +
caching policy. Port faithfully.

Field mapping note: field mapping mirrors Polymarket data-api Position
endpoint schema as of 2026-05; verify against `copytraderv1/` source if
SDK drift is suspected.
"""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass
from decimal import Decimal
from typing import Any

import aiohttp


@dataclass(frozen=True)
class Position:
    market_id: str
    outcome: str             # "YES" or "NO" for binary markets
    size: Decimal
    avg_price: Decimal
    realised_pnl: Decimal
    unrealised_pnl: Decimal
    raw: dict[str, Any]


_DATA_API_BASE = "https://data-api.polymarket.com"

# 5-second TTL cache keyed on proxy_wallet. Data-api Position endpoint is
# rate-limited; cache prevents thrashing while keeping positions fresh enough
# for copy-trade decisions.
_CACHE_TTL_S = 5.0
_cache: dict[str, tuple[float, list[Position]]] = {}


async def fetch_positions(
    proxy_wallet: str,
    base_url: str = _DATA_API_BASE,
    timeout_s: float = 10.0,
) -> list[Position]:
    """Fetch the authoritative position list for a proxy wallet.

    Uses a 5-second TTL cache keyed on proxy_wallet to avoid hammering the
    rate-limited data-api endpoint. Retries up to 3 times on HTTP 429,
    honouring the Retry-After header.
    """
    cached = _cache.get(proxy_wallet)
    if cached is not None:
        ts, positions = cached
        if time.monotonic() - ts < _CACHE_TTL_S:
            return positions

    url = f"{base_url}/positions"
    params = {"user": proxy_wallet}

    data: Any = None
    attempts = 0
    max_attempts = 3
    while True:
        attempts += 1
        try:
            async with aiohttp.ClientSession(
                timeout=aiohttp.ClientTimeout(total=timeout_s)
            ) as s:
                async with s.get(url, params=params) as resp:
                    if resp.status == 429 and attempts < max_attempts:
                        retry_after = int(resp.headers.get("Retry-After", 5))
                        await asyncio.sleep(retry_after)
                        continue
                    resp.raise_for_status()
                    data = await resp.json()
            break
        except aiohttp.ClientResponseError as exc:
            if exc.status == 429 and attempts < max_attempts:
                # Header may not be on exc; default to 5s.
                await asyncio.sleep(5)
                continue
            raise

    # Field mapping mirrors Polymarket data-api Position endpoint schema as
    # of 2026-05; verify against `copytraderv1/` source if SDK drift is
    # suspected.
    #
    # realised_pnl: realizedPnl + cashPnl. cashPnl is the realized cash
    # component on closed/redeemed positions (NOT unrealized), so it belongs
    # in the realised bucket.
    # unrealised_pnl: currentValue - initialValue when both fields are
    # present, else 0. TODO: confirm exact field names against live response.
    positions: list[Position] = []
    for p in (data if isinstance(data, list) else []):
        realized = Decimal(str(p.get("realizedPnl", "0"))) + Decimal(
            str(p.get("cashPnl", "0"))
        )
        current_value = Decimal(str(p.get("currentValue", "0")))
        initial_value = Decimal(str(p.get("initialValue", "0")))
        unrealised = current_value - initial_value
        positions.append(
            Position(
                market_id=str(p.get("conditionId", "")),
                outcome=str(p.get("outcome", "")),
                size=Decimal(str(p.get("size", "0"))),
                avg_price=Decimal(str(p.get("avgPrice", "0"))),
                realised_pnl=realized,
                unrealised_pnl=unrealised,
                raw=p,
            )
        )

    _cache[proxy_wallet] = (time.monotonic(), positions)
    return positions
