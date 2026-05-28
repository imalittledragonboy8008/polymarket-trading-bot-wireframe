# Polymarket Trading Bot Wireframe

A copy-as-template directory for scaffolding new Polymarket trading bots.

## What this is

Run `./init.sh` and answer a few questions to produce a fully self-contained Polymarket bot directory at the workspace root, sibling to this one. The generated bot owns its files outright and has zero runtime dependency on this wireframe.

## Usage

```bash
./init.sh
```

## What gets generated

See [docs/v0.1-spec.md](docs/v0.1-spec.md) for the full specification.

## Architecture

This wireframe is one of three independent wireframes (polymarket / crypto / stock) at the workspace root. They share no code — by design. See `docs/v0.1-spec.md` Section 2-3 for rationale.

## Captured bug fixes

`venue_toolkit/` encodes Polymarket-specific bug workarounds discovered in `copytraderv1`. Every new bot inherits the workaround at scaffold time. See each file's header comment for the bug being mitigated.
