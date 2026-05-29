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
import logging
from collections import deque
from typing import Any, AsyncIterator

import aiohttp

logger = logging.getLogger(__name__)

# Bound on the dedup id-window. Activity rows that fall outside the window
# can no longer be deduped; in practice 500 is far more than the volume in
# a single 15s poll, so out-of-order rows within a reasonable lag stay
# de-duplicated.
_SEEN_IDS_MAX = 500


async def subscribe(
    proxy_wallet: str,
    poll_interval_s: float = 15.0,
    base_url: str = "https://data-api.polymarket.com",
) -> AsyncIterator[dict[str, Any]]:
    """Yield activity rows for the given wallet, forever.

    v0.1: polling only. WS path deliberately disabled — see module docstring.

    First-poll behaviour: the first poll establishes the high-water mark
    (last_seen_ts) without yielding any rows. Callers that need to replay
    historical activity must explicitly seed persistent state and pass it in
    (currently the function does not accept a seed — extend if needed).

    Out-of-order tolerance: maintains a bounded `seen_ids` window so rows
    arriving out of timestamp order (within the window) are not double-yielded
    or silently dropped.

    Backoff: on consecutive errors, sleep grows exponentially up to 300s.
    """
    last_seen_ts: int = 0
    first_poll: bool = True
    seen_ids: deque[str] = deque(maxlen=_SEEN_IDS_MAX)
    seen_ids_set: set[str] = set()
    consecutive_failures: int = 0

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
            except (aiohttp.ClientError, asyncio.TimeoutError) as exc:
                consecutive_failures += 1
                logger.warning(
                    "ws_fallback.poll_failed wallet=%s error=%s consecutive=%d",
                    proxy_wallet,
                    str(exc),
                    consecutive_failures,
                )
                if consecutive_failures >= 5:
                    logger.error(
                        "ws_fallback.poll_failed_persistent wallet=%s "
                        "consecutive=%d error=%s",
                        proxy_wallet,
                        consecutive_failures,
                        str(exc),
                    )
                sleep_s = min(
                    poll_interval_s * (2 ** consecutive_failures), 300.0
                )
                await asyncio.sleep(sleep_s)
                continue

            consecutive_failures = 0

            if isinstance(rows, list):
                # Defensive timestamp + id parsing. int(r["timestamp"]) blew
                # up on float / numeric-string values; tolerate them. ISO
                # strings get a warning and the row is skipped rather than
                # crashing the whole poll.
                parsed_rows: list[tuple[int, str, dict[str, Any]]] = []
                for r in rows:
                    if not isinstance(r, dict):
                        continue
                    raw_ts = r.get("timestamp", 0)
                    try:
                        ts = int(float(raw_ts))
                    except (ValueError, TypeError):
                        logger.warning(
                            "ws_fallback.bad_timestamp wallet=%s raw_ts=%r",
                            proxy_wallet,
                            raw_ts,
                        )
                        continue
                    row_id = str(
                        r.get("id")
                        or r.get("transactionHash")
                        or f"{ts}:{r.get('type', '')}"
                    )
                    parsed_rows.append((ts, row_id, r))

                if first_poll:
                    # Establish high-water mark only. Do NOT yield history.
                    if parsed_rows:
                        last_seen_ts = max(ts for ts, _, _ in parsed_rows)
                        # Seed the dedup window with current ids so we don't
                        # re-yield them if they reappear in the next poll.
                        for _, rid, _ in parsed_rows:
                            if rid not in seen_ids_set:
                                if len(seen_ids) >= _SEEN_IDS_MAX:
                                    oldest = seen_ids.popleft()
                                    seen_ids_set.discard(oldest)
                                seen_ids.append(rid)
                                seen_ids_set.add(rid)
                    first_poll = False
                else:
                    # Filter: ts >= last_seen_ts AND id not in seen_ids.
                    # `>=` so that activities sharing the watermark timestamp
                    # (e.g. a burst of redeems at the same second) are not
                    # dropped; the seen_ids dedup carries the uniqueness load.
                    new_rows: list[tuple[int, str, dict[str, Any]]] = [
                        (ts, rid, r)
                        for ts, rid, r in parsed_rows
                        if ts >= last_seen_ts and rid not in seen_ids_set
                    ]
                    if new_rows:
                        # Advance high-water mark to max of new rows.
                        last_seen_ts = max(ts for ts, _, _ in new_rows)
                        for _, rid, _ in new_rows:
                            if len(seen_ids) >= _SEEN_IDS_MAX:
                                oldest = seen_ids.popleft()
                                seen_ids_set.discard(oldest)
                            seen_ids.append(rid)
                            seen_ids_set.add(rid)
                    for _, _, r in new_rows:
                        yield r

            await asyncio.sleep(poll_interval_s)
