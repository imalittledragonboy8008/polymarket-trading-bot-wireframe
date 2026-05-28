"""Top-level CLI dispatch."""

from __future__ import annotations

import typer

from {{bot_name}}.cli import backfill as backfill_cmd
from {{bot_name}}.cli import doctor as doctor_cmd

app = typer.Typer(help="{{bot_name}} — Polymarket trading bot CLI")


@app.command()
def run() -> None:
    """Start the bot supervisor (foreground)."""
    from {{bot_name}}.supervisor import run_forever

    run_forever()


app.command(name="doctor")(doctor_cmd.doctor)
app.command(name="backfill")(backfill_cmd.backfill)


if __name__ == "__main__":
    app()
