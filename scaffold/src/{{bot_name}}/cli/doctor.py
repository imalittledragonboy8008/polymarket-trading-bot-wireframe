"""In-process diagnostics. Complement to scripts/doctor.sh.

scripts/doctor.sh checks the *environment* (uv, .env, network).
This command checks *config + runtime objects* (config parses, db opens,
venue client can authenticate).
"""

from __future__ import annotations

import typer

from {{bot_name}}.config import load_config


def doctor(verbose: bool = typer.Option(False, "--verbose", "-v")) -> None:
    """Run in-process diagnostics and exit."""
    typer.echo("Loading config...")
    cfg = load_config()
    if verbose:
        typer.echo(f"  safety.mode = {cfg.safety.mode}")
        typer.echo(f"  health.port = {cfg.health.port}")
        typer.echo(f"  polymarket.ws_enabled = {cfg.polymarket.ws_enabled}")

    typer.echo("Config OK.")
    # Future: open db, instantiate venue client, etc.
