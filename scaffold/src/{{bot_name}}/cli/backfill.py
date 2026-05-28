"""Reserved for bot-specific historical-data backfill.

The wireframe ships an empty stub. Each bot fills it with its own backfill
logic (leaderboard history for copytrader, candle data for arb, etc.).
"""

from __future__ import annotations

import typer


def backfill(since: str = typer.Option(..., help="ISO timestamp")) -> None:
    """Bot-specific backfill — fill in per bot."""
    typer.echo(f"backfill since={since} — not yet implemented for this bot")
