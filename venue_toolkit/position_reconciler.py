"""Position reconciler that uses the Polymarket Position endpoint.

Mitigates: project_copytrader_pnl_gap
    Deriving positions from Activity rows misses PnL on REDEEM rows, because
    the SDK's Activity model lacks the PnL field on that type. Result: stale
    or zero PnL on any wallet that has ever redeemed.

Workaround: skip Activity-derived position math. Query the dedicated Position
endpoint (gamma-api) for the authoritative view. Cache it briefly; the
endpoint is rate-limited.

Port note: copytraderv1 holds the exact endpoint URL + auth requirements +
caching policy. Port faithfully.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import aiohttp


@dataclass(frozen=True)
class Position:
    market_id: str
    outcome: str             # "YES" or "NO" for binary markets
    size: float
    avg_price: float
    realised_pnl: float
    unrealised_pnl: float
    raw: dict[str, Any]


_GAMMA_BASE = "https://gamma-api.polymarket.com"


async def fetch_positions(
    proxy_wallet: str,
    base_url: str = _GAMMA_BASE,
    timeout_s: float = 10.0,
) -> list[Position]:
    """Fetch the authoritative position list for a proxy wallet."""
    url = f"{base_url}/positions"
    params = {"user": proxy_wallet}
    async with aiohttp.ClientSession(
        timeout=aiohttp.ClientTimeout(total=timeout_s)
    ) as s:
        async with s.get(url, params=params) as resp:
            resp.raise_for_status()
            data = await resp.json()

    return [
        Position(
            market_id=str(p.get("conditionId", "")),
            outcome=str(p.get("outcome", "")),
            size=float(p.get("size", 0.0)),
            avg_price=float(p.get("avgPrice", 0.0)),
            realised_pnl=float(p.get("realizedPnl", 0.0)),
            unrealised_pnl=float(p.get("cashPnl", 0.0)),
            raw=p,
        )
        for p in (data if isinstance(data, list) else [])
    ]
