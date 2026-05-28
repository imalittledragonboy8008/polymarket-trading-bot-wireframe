# Archetype Configs

Reference `*.toml.tmpl` files. `init.sh` copies one to `<bot_name>.toml`
in the generated bot, substituting `{{bot_name}}`.

## v0.1

- `copytrader.toml.tmpl` + `copytrader.permissive.toml.tmpl`

## Deferred to v0.2

- `arbitrage.toml.tmpl` — min-edge thresholds, market-pair definitions
- `market_maker.toml.tmpl` — spread targets, inventory limits
- `observer.toml.tmpl` — read-only defaults
