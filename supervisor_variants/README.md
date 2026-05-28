# Supervisor Variants

Reference implementations of the bot main loop. Exactly one is copied by `init.sh` into the generated bot as `src/<bot_name>/supervisor.py`.

## v0.1

- `reactive_poller.py` — poll → process → sleep. Right for copytrader, simple arb, resolution sniper.

## Deferred to v0.2

- `two_sided_quoter.py` — bid/ask maintenance loop for market-makers
- `event_driven.py` — WebSocket subscriber + handler dispatch
