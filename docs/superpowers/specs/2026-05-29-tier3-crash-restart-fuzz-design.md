# Tier 3 — Crash/Restart Idempotency Fuzz

**Status:** design approved 2026-05-29
**Owner:** wireframe maintainer
**Defends:** F9 (`IntentLedger.record` returns bool on duplicate), F19 (`resolve` raises on double-resolve), F25/F26 (sqlite WAL durability) under real crash conditions, not just unit-test simulations.

## Purpose

Tier 2 proves the ledger contracts hold under cooperative shutdown. Tier 3 proves they hold when the OS rips the process away mid-flight. We assert no order is double-filled, no intent is lost, recovery is bounded, and the WAL survives.

## Architecture

Three components, each with one responsibility:

| Component | Location | Responsibility |
|---|---|---|
| `test_crash_restart_fuzz.sh` | `tests/` (wireframe) | Scaffold a real bot once; loop `spawn → random sleep → SIGKILL → respawn`; invoke audit. Knows nothing about the ledger schema. |
| `fuzz_runner.py.tmpl` | `tests/` (wireframe) → rendered into bot at `tests/fuzz_runner.py` | The device under test. Minimal asyncio loop using the bot's own `IntentLedger`. Owns the deterministic intent stream and the recovery-on-start logic. |
| `fuzz_audit.py` | `tests/` (wireframe) | Pure-stdlib post-run audit. Reads `intent.db` + `venue_orders.jsonl` from filesystem and checks four invariants. Decoupled so a failed run can be re-audited forensically. |

The seam is sharp: harness owns process lifecycle, runner owns business logic, audit owns invariant checking. A bug in any one cannot silently mask a bug in another.

```
wireframe/tests/
├── test_crash_restart_fuzz.sh
├── fuzz_runner.py.tmpl
└── fuzz_audit.py

at runtime:
  [harness] ──scaffold once──▶ fuzz_bot/                       (real init.sh output)
                                ├── src/fuzz_bot/...            (production scaffold, untouched)
                                ├── tests/fuzz_runner.py        (rendered from .tmpl)
                                └── state/
                                    ├── intent.db               (the real IntentLedger)
                                    └── venue_orders.jsonl      (the fake venue sink)

  [harness] ──cycle loop──▶ subprocess: uv run python tests/fuzz_runner.py ...
                              │
                              │   tick: place_order(seq=N)
                              │     1. ledger.record(intent)
                              │     2. O_APPEND + fsync to venue_orders.jsonl
                              │     3. ledger.resolve(key, confirmed)
                              │
                              │   recovery on start:
                              │     for each ledger.pending() intent:
                              │       if key in venue_orders.jsonl → resolve confirmed
                              │       else                          → re-attempt venue write + resolve
                              ▼
                            SIGKILL after random t ∈ [0.1, 2.0]s

  [harness] ──after N cycles──▶ fuzz_audit.py reads intent.db + venue_orders.jsonl
                                 → asserts 4 invariants → exit 0 / 1
```

## Components

### `test_crash_restart_fuzz.sh`

~80 lines of bash. Env-overridable knobs at the top:

```bash
CYCLES=${TIER3_CYCLES:-20}              # number of spawn/kill cycles
MIN_RUN_MS=${TIER3_MIN_RUN_MS:-100}     # min subprocess lifetime before SIGKILL
MAX_RUN_MS=${TIER3_MAX_RUN_MS:-2000}    # max subprocess lifetime before SIGKILL
TICK_INTERVAL_MS=${TIER3_TICK_MS:-25}   # bot's per-tick sleep
MAX_SEQ=${TIER3_MAX_SEQ:-10000}         # total intent ceiling across the whole run (shared across cycles)
```

Defaults give ~45–50s total runtime: ~15s scaffold + uv sync, ~25s cycle loop (mean cycle ≈ 1.05s × 20 + ~200ms subprocess startup per cycle), ~5s audit. Sits between Tier 2 (~30s) and a paranoid Tier 5. Operators can crank `CYCLES=200` for nightly runs.

Flow:
1. Scaffold `fuzz_bot` via `init.sh --no-git --name=fuzz_bot --mode=trades --state=yes --backtest=no`.
2. `uv sync --extra dev`, then `python scripts/migrate.py`.
3. Render `fuzz_runner.py.tmpl` into `fuzz_bot/tests/fuzz_runner.py` (the same `{{bot_name}}` substitution `init.sh` does). Run as a script, not a module — `tests/` is not packaged by the bot's pyproject, but `uv run python tests/fuzz_runner.py` resolves the `fuzz_bot.*` imports through the installed venv.
4. Cycle loop: spawn subprocess in background, sleep `random_ms(MIN_RUN_MS, MAX_RUN_MS)`, `kill -KILL $PID`, `wait $PID || true`.
5. Final clean run with `--recover-only` flag to drain any straggler pending intents (defends S3: bounded recovery).
6. Invoke `python tests/fuzz_audit.py state/intent.db state/venue_orders.jsonl`. Propagate exit code.

Random sleep uses `python -c "import random; print(random.randint($MIN_RUN_MS, $MAX_RUN_MS))"` rather than `$RANDOM` (range too small).

### `fuzz_runner.py.tmpl` (rendered into the bot)

~150 lines. Script entry: `python tests/fuzz_runner.py` (run from the bot's working dir; imports `{{bot_name}}.intent_log.ledger` through the installed venv). CLI flags (argparse):

- `--db PATH` — intent ledger sqlite file
- `--venue PATH` — venue JSONL file
- `--tick-ms INT` — sleep between ticks
- `--max-seq INT` — stop after placing this many intents
- `--recover-only` — run recovery, then exit; skip the steady-state loop

Three functions:

**`recover(ledger: IntentLedger, venue_path: Path) -> int`**
Build a set of `idempotency_key` values from `venue_orders.jsonl` (skip lines that fail `json.loads` — they are truncated mid-fsync, which is itself part of what we're testing the recovery against). For each `intent in ledger.pending()`:
- If `intent.idempotency_key in venue_keys`: the venue accepted the order before the crash, the resolve just didn't run. Call `ledger.resolve(key, Outcome(status="confirmed", detail={"recovered": True}))`.
- Else: the venue write either never happened or was a truncated line (treated as never-happened). Re-attempt: append a fresh venue line, fsync, then resolve.

Returns the count of intents reconciled. The recovered/lost distinction is logged via `structlog` so a forensic run can read the JSON output.

**`async def tick(ledger, venue_fd, seq) -> None`**
1. Build `Intent(idempotency_key=f"order-{seq:06d}", kind="place_order", payload={"seq": seq, "ts_ns": time.time_ns()})`.
2. `inserted = ledger.record(intent)`. If `False`: this is a bug — recovery should have advanced `seq` past any already-recorded keys. Log error and raise; the harness will see a non-zero exit on the cycle (which the cycle loop treats as a normal crash; the audit catches the resulting state).
3. Write JSONL line via `os.write(venue_fd, line.encode() + b"\n")` to the `O_APPEND|O_WRONLY|O_CREAT` fd, then `os.fsync(venue_fd)`.
4. `ledger.resolve(key, Outcome(status="confirmed", detail={}))`.

**`async def main() -> None`**
- Open ledger and venue fd.
- `recover()` always runs first.
- Determine next `seq` as `max(existing) + 1` by querying `SELECT MAX(idempotency_key) FROM intent_log` (lexicographically safe because of `:06d` padding). If the query returns `NULL` (empty ledger), start at `seq=1`.
- If `--recover-only`: exit.
- Else: loop `await tick(seq); seq += 1; await asyncio.sleep(tick_ms/1000)` until `seq > max_seq` or SIGTERM received.

`SIGTERM` triggers a cooperative shutdown (close ledger, close fd). `SIGKILL` is what the harness uses — uncatchable, by design.

### `fuzz_audit.py`

~120 lines, stdlib only. Signature: `python fuzz_audit.py <intent.db> <venue.jsonl> [--strict]`.

Reads both files, computes four metrics, prints a structured report, exits 0 if hard invariants hold.

```python
@dataclass
class AuditResult:
    venue_total: int
    venue_unique: int
    venue_truncated_lines: int
    ledger_total: int
    ledger_resolved: int
    ledger_pending: int
    H1_dupes: list[str]          # hard fail
    H2_lost: list[str]           # hard fail
    S3_still_pending: list[str]  # soft fail
    S4_integrity: str            # "ok" or sqlite error
```

Invariant checks:

- **H1 (no double-fill):** `dupes = [k for k, c in Counter(venue_keys).items() if c > 1]`. The JSONL list, not a set — duplicates are exactly what we are looking for.
- **H2 (no lost intent):** `lost = [row.key for row in ledger_rows if row.outcome_json is None and row.key not in venue_keys_set]`. A pending intent with no venue trace, after the final `--recover-only` pass, means we either lost the venue line (test bug) or the recovery missed it (real bug).
- **S3 (bounded recovery):** `still_pending = [row.key for row in ledger_rows if row.outcome_json is None]`. After `--recover-only`, this should be empty. Prints warning if not.
- **S4 (schema integrity):** `PRAGMA integrity_check` → expects `"ok"`.

Exits non-zero if `len(H1_dupes) > 0` or `len(H2_lost) > 0`. `--strict` also treats S3/S4 as hard fails.

## Data Flow

### Steady-state tick (no crash)

```
seq=N tick
  ledger.record(Intent(key=order-000N, ...))    → row inserted, outcome=NULL
  os.write(fd, json_line)  +  os.fsync(fd)      → venue line durable
  ledger.resolve(key=order-000N, confirmed)     → outcome populated
seq=N+1 tick
  ...
```

### Crash windows (the three that matter)

```
W1: SIGKILL between record() and venue write
    state: ledger has pending row, venue has no line
    recovery: re-attempt venue write, then resolve
    invariant: no double-fill (key never reached venue before crash)
                                                    [proves recover() retry is safe]

W2: SIGKILL between venue write+fsync and resolve()
    state: ledger has pending row, venue has the line
    recovery: see key in venue → resolve as confirmed (no re-attempt)
    invariant: no double-fill (recovery doesn't re-write)
                                                    [proves recover() detect-then-skip works]

W3: SIGKILL mid-fsync of venue write
    state: ledger has pending row, venue has a truncated/partial line at EOF
    recovery: truncated line fails json.loads → ignored; key not in venue_keys → W1 path
    invariant: no double-fill (truncated line was never accepted by audit either)
                                                    [proves truncation doesn't poison either side]
```

Random kill in `[0.1, 2.0]s` with `tick_interval=25ms` exercises ~5–80 ticks per cycle, statistically hitting all three windows over 20 cycles.

### Recovery on startup

```
open ledger
open venue (O_APPEND|O_WRONLY|O_CREAT, then read entire file for audit-side set)
pending = ledger.pending()  # may be empty in steady state
for intent in pending:
    if intent.key in venue_keys: ledger.resolve(intent.key, confirmed)
    else:                        os.write+fsync venue; ledger.resolve(intent.key, confirmed)
next_seq = MAX(idempotency_key in ledger) + 1
if --recover-only: exit
loop ticks
```

The recovery is **idempotent**: calling it twice in a row on the same state is a no-op (second call finds no pending rows).

## Error Handling

The fuzz is designed to crash. Most error paths are not unusual conditions — they are the test. But there are genuine failures we must distinguish from intentional crashes:

| Failure mode | Detection | Response |
|---|---|---|
| `init.sh` or `uv sync` fails | Non-zero exit on setup | Harness aborts before cycle loop; test fails with clear message |
| Subprocess exits cleanly (not killed) before `MAX_RUN_MS` | `wait $PID` returns 0 before timer fires | OK — bot finished `max_seq` orders; log and continue to audit |
| Subprocess exits with non-zero before SIGKILL | `wait $PID` returns N>0, N!=137 | Real crash in bot code (e.g., F9 contract violation). Log stderr, continue to audit — the audit will surface the underlying state |
| `ledger.record()` returns `False` during steady-state tick | Code path reached at runtime | Recovery logic missed an existing row. `raise` to force the subprocess to exit nonzero; audit surfaces it |
| `ledger.resolve()` raises `IntentAlreadyResolvedError` | Caught by runner | Re-resolve attempt = test bug. `raise`. Audit surfaces it |
| sqlite returns `database is locked` | Caught in runner | Should not happen with one writer + WAL; if it does, log and continue. Audit will catch any missing resolve |
| Venue JSONL truncated line | `json.JSONDecodeError` in recover() and audit | Skip the line, increment `venue_truncated_lines` counter. This is **expected** under W3 and is not a failure |

The harness never uses `set +e` — every step that can fail is checked. The runner uses `structlog` so failures emit JSON and can be grep'd from the cycle's stderr (which the harness tees to `/tmp/tier3-cycle-$i.log`).

**What we explicitly do NOT defend against here:**
- Disk full mid-fsync (out of scope; the venue would error and the bot would crash, which is correct)
- Concurrent writers to the venue file (the design has one writer per process; only one process at a time)
- Clock skew across cycles (`time.time_ns()` is monotonic-enough for this test)

## Testing

The fuzz is itself a test, so "testing the test" is meta. Two layers:

### Layer 1 — Smoke test in the harness

Before the cycle loop, the harness runs a single `--recover-only` invocation against an empty ledger to confirm the rendered `fuzz_runner.py` at least imports cleanly and exits zero. This catches template rendering bugs without burning 60 seconds first.

### Layer 2 — Negative-control unit test for the audit

`fuzz_audit.py` ships with a `if __name__ == "__main__" and "--self-test" in sys.argv:` branch that:

1. Constructs a synthetic `intent.db` with one row that has `outcome_json=NULL` and a key not in the venue.
2. Constructs a synthetic `venue.jsonl` with one duplicate key.
3. Runs the audit functions.
4. Asserts H1 catches the dupe AND H2 catches the lost intent.
5. Cleans up.

This proves the audit reports false alarms loudly. Without it, a no-op audit would "pass" any run and we would never know.

### Layer 3 — Integration: the cycle loop itself

The 20-cycle default IS the integration test. If H1 fires, that is the smoking gun for an F9 regression. If H2 fires, the recovery path has a hole.

## Knobs and Operator Modes

| Mode | Env | Use case |
|---|---|---|
| CI | defaults (20 cycles, ~60s) | Every PR. Fits the test ladder. |
| Paranoid | `TIER3_CYCLES=200` | Nightly. ~10min. Used before any v0.1.x release. |
| Fast iteration | `TIER3_CYCLES=3 TIER3_MAX_RUN_MS=300` | Local dev when iterating on `fuzz_runner.py`. ~10s. |
| Forensic | run audit alone against existing `state/` dir | After a failed run, re-audit without rerunning the fuzz. `python tests/fuzz_audit.py /path/to/state/intent.db /path/to/state/venue_orders.jsonl --strict` |

## Open Questions / Deferred

- **Should the fuzz also kill the parent (harness) at random points?** Not in v1. The harness has no persistent state to corrupt; killing it is equivalent to the operator pressing Ctrl-C, which we already test in Tier 2.
- **macOS vs Linux:** `os.fsync` and `O_APPEND` behave the same on both, but the granularity of `kill -KILL` propagation may differ. We accept slight cross-platform variance; if Tier 3 ever flakes only on one OS, that itself is a finding.
- **WAL checkpoint behavior under SIGKILL:** SQLite's WAL is designed to recover from a crash mid-write by replaying the WAL on next open. We are implicitly testing this. If S4 ever fails, that is a finding worth escalating.

## Out of Scope for Tier 3 (defer to Tier 4/5)

- Static rule checks (Tier 4): "no bare except", "no float(.*pnl)", etc.
- Paper-trade soak against live Polymarket (Tier 5).
- Network failure injection (transient HTTP errors against real venue) — separate concern, not idempotency.
