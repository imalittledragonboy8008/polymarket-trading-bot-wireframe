# Polymarket Venue Toolkit

These files are copied as-is by `init.sh` into `src/{{bot_name}}/venue/` in the generated bot. They encode bug workarounds discovered while operating `copytraderv1`. Each file's header comment names the bug being mitigated and points to the relevant memory slug.

## Files

| File | Mitigates |
|---|---|
| `clob_client.py` | (no specific bug — base wrapper) |
| `activity_parser.py` | SDK fails on REFERRAL_REWARD rows → `project_copytrader_sdk_referral_reward` |
| `position_reconciler.py` | SDK lacks PnL on REDEEM rows → `project_copytrader_pnl_gap` |
| `ws_fallback.py` | Public ws-live-data has no proxyWallet filter → `project_copytrader_ws_broken` |
| `wallet_ops.py` | (no specific bug — proxy wallet utilities) |

## Editing

Edits here only affect FUTURE scaffolds. To propagate a fix to an existing bot, copy the edited file into the bot's `src/<bot_name>/venue/` manually.
