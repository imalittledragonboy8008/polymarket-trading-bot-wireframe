# Polymarket Trading Bot Wireframe — v0.1

Scaffold a new Polymarket trading bot from this directory in one command. The generated bot is fully self-contained and shares no runtime code with this wireframe or with other generated bots.

## Quickstart

```bash
./init.sh
```

You'll be prompted for:
- Bot name (snake_case)
- Bot mode (`trades` | `observes_only`)
- Persistent state (`yes` | `no`)
- Backtest harness (`yes` | `no`)

The bot is created as a sibling of this directory at `../<bot_name>/`.

Non-interactive form:

```bash
./init.sh --name=my_bot --mode=trades --state=yes --backtest=no --no-git
```

## What gets generated

See [`docs/v0.1-spec.md`](docs/v0.1-spec.md) for the full specification of the generated bot layout, conventions, and reuse claims.

## What's in this wireframe

- `scaffold/` — generic bot files (templated with `{{bot_name}}`)
- `venue_toolkit/` — Polymarket-specific files capturing known SDK bug workarounds (REFERRAL_REWARD parse, missing PnL on REDEEM, broken ws-live-data filter)
- `supervisor_variants/` — reference main-loop implementations (v0.1: `reactive_poller.py` only)
- `archetypes/` — config templates per bot use case (v0.1: copytrader only)
- `init.sh` — orchestrator
- `tests/test_scaffold.sh` — end-to-end test that scaffolds a bot and verifies structure

## Architecture

This wireframe is one of three independent wireframes (`(polymarket)`, `(crypto)`, `(stock)`) at the workspace root. They share **no code** — by design. See [`docs/v0.1-spec.md`](docs/v0.1-spec.md) Section 2-3 for rationale.

## Updates and provenance

Each generated bot records the wireframe commit SHA at scaffold time in `.scaffold-version`. To check what's changed since a bot was scaffolded:

```bash
cd "(polymarket) trading bot wireframe"
git log $(cat ../<bot_name>/.scaffold-version)..HEAD
```

**Updates to this wireframe never propagate to existing generated bots** — by design. To pick up a fix in an existing bot, copy the relevant file manually.

## Versioning

- **v0.1** (this release): copytrader archetype, reactive_poller supervisor, full venue toolkit
- **v0.2** (planned): arbitrage / market_maker / observer archetypes, additional supervisor variants
