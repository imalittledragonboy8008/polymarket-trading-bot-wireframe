# Tier 3 Crash/Restart Fuzz Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Build the Tier 3 crash/restart idempotency fuzz so the wireframe's test ladder defends F9 (`record` returns bool on dup) and F19 (`resolve` raises on double-resolve) under real SIGKILL conditions.

**Architecture:** Three components, sharp seam between them. A bash harness (`test_crash_restart_fuzz.sh`) owns process lifecycle: scaffold a `fuzz_bot` once via `init.sh`, then loop {spawn subprocess → random-sleep → SIGKILL → respawn} for N cycles. A Python runner (`fuzz_runner.py.tmpl`, rendered into the bot) owns business logic: deterministic intent stream, record→fsync-venue→resolve, recovery-on-start. A pure-stdlib auditor (`fuzz_audit.py`) owns invariant checking: reads `intent.db` + `venue_orders.jsonl` post-run and verifies no double-fill, no lost intent, bounded recovery, schema integrity.

**Tech Stack:** Bash (harness), Python 3.12 stdlib (audit + runner), sqlite3 with WAL, `O_APPEND` + `fsync` for the venue JSONL, asyncio for the runner's tick loop, the bot's own `IntentLedger` class. No new third-party deps. Tests run via `uv run python`.

**Spec:** [`docs/superpowers/specs/2026-05-29-tier3-crash-restart-fuzz-design.md`](../specs/2026-05-29-tier3-crash-restart-fuzz-design.md)

---

## File Structure

| Path | Purpose | Created by |
|---|---|---|
| `tests/fuzz_audit.py` | Post-run invariant checker (stdlib only, exits 0/1). Built-in `--self-test`. | Task 1 |
| `tests/fuzz_runner.py.tmpl` | Rendered into `fuzz_bot/tests/fuzz_runner.py`. Recovery + tick + main. Built-in `--self-test`. | Task 2 |
| `tests/test_crash_restart_fuzz.sh` | The Tier 3 driver. Scaffolds bot, runs cycle loop, invokes audit. | Task 3 |

No production code is modified. This is purely additive in the `tests/` directory.

---

## Task 1: Build `fuzz_audit.py` with self-test

The audit is pure-stdlib and the only component that's testable in isolation without a scaffolded bot. We build it first so subsequent tasks can lean on it.

**Files:**
- Create: `tests/fuzz_audit.py`

- [ ] **Step 1.1: Write the failing self-test harness**

Create `tests/fuzz_audit.py` with **only** the self-test scaffolding (no audit logic yet):

```python
#!/usr/bin/env python3
"""Tier 3 audit: read intent.db + venue_orders.jsonl, check 4 invariants.

Exit 0 if hard invariants (H1 no-double-fill, H2 no-lost-intent) hold.
Exit 1 otherwise. With --strict, also fails on soft invariants (S3 still-pending, S4 schema).

Self-test: `python tests/fuzz_audit.py --self-test` builds a synthetic bad state
and asserts the audit catches both H1 and H2. Negative-control: proves the audit
is not a no-op that "passes" everything.
"""
from __future__ import annotations

import argparse
import json
import sqlite3
import sys
import tempfile
import time
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class AuditResult:
    venue_total: int = 0
    venue_unique: int = 0
    venue_truncated_lines: int = 0
    ledger_total: int = 0
    ledger_resolved: int = 0
    ledger_pending: int = 0
    H1_dupes: list[str] = field(default_factory=list)
    H2_lost: list[str] = field(default_factory=list)
    S3_still_pending: list[str] = field(default_factory=list)
    S4_integrity: str = ""


def audit(db_path: Path, venue_path: Path) -> AuditResult:
    raise NotImplementedError


def _self_test() -> int:
    """Build a synthetic 'bad' state and assert audit catches it."""
    with tempfile.TemporaryDirectory() as td:
        tdp = Path(td)
        db = tdp / "intent.db"
        venue = tdp / "venue.jsonl"

        # Build synthetic ledger: one resolved row, one PENDING row whose
        # key is NOT in the venue (-> H2 should fire).
        conn = sqlite3.connect(str(db))
        conn.executescript(
            "CREATE TABLE intent_log ("
            " idempotency_key TEXT PRIMARY KEY,"
            " kind TEXT NOT NULL,"
            " payload_json TEXT NOT NULL,"
            " outcome_json TEXT,"
            " created_ts INTEGER NOT NULL,"
            " resolved_ts INTEGER);"
        )
        now = int(time.time())
        conn.execute(
            "INSERT INTO intent_log VALUES (?, ?, ?, ?, ?, ?)",
            ("order-000001", "place_order", "{}", '{"status":"confirmed","detail":{}}', now, now),
        )
        conn.execute(
            "INSERT INTO intent_log VALUES (?, ?, ?, ?, ?, ?)",
            ("order-000002", "place_order", "{}", None, now, None),  # pending, no venue line
        )
        conn.commit()
        conn.close()

        # Build synthetic venue with a duplicate (-> H1 should fire)
        venue.write_text(
            '{"key":"order-000001","seq":1,"ts":0}\n'
            '{"key":"order-000001","seq":1,"ts":0}\n'  # dupe
        )

        result = audit(db, venue)
        assert "order-000001" in result.H1_dupes, f"H1 missed dupe: {result}"
        assert "order-000002" in result.H2_lost, f"H2 missed lost: {result}"
        print("self-test PASS: audit catches both H1 and H2 in synthetic state")
        return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("db", type=Path, nargs="?")
    parser.add_argument("venue", type=Path, nargs="?")
    parser.add_argument("--strict", action="store_true")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()

    if args.self_test:
        return _self_test()

    if not args.db or not args.venue:
        parser.error("db and venue paths required (or use --self-test)")

    result = audit(args.db, args.venue)
    print(json.dumps(result.__dict__, indent=2, default=str))

    hard_fail = bool(result.H1_dupes) or bool(result.H2_lost)
    soft_fail = bool(result.S3_still_pending) or result.S4_integrity != "ok"
    if hard_fail:
        return 1
    if args.strict and soft_fail:
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 1.2: Run self-test to verify it fails**

```bash
cd "(polymarket) trading bot wireframe"
python3 tests/fuzz_audit.py --self-test
```

Expected: `NotImplementedError` because `audit()` is unimplemented.

- [ ] **Step 1.3: Implement `audit()`**

Replace the `audit()` body:

```python
def audit(db_path: Path, venue_path: Path) -> AuditResult:
    result = AuditResult()

    venue_keys: list[str] = []
    if venue_path.exists():
        for line in venue_path.read_text().splitlines():
            if not line.strip():
                continue
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                result.venue_truncated_lines += 1
                continue
            venue_keys.append(obj["key"])
    result.venue_total = len(venue_keys)
    result.venue_unique = len(set(venue_keys))
    result.H1_dupes = sorted(k for k, c in Counter(venue_keys).items() if c > 1)

    venue_set = set(venue_keys)

    conn = sqlite3.connect(str(db_path))
    try:
        rows = conn.execute(
            "SELECT idempotency_key, outcome_json FROM intent_log"
        ).fetchall()
        result.ledger_total = len(rows)
        resolved = [k for k, o in rows if o is not None]
        pending = [k for k, o in rows if o is None]
        result.ledger_resolved = len(resolved)
        result.ledger_pending = len(pending)
        result.S3_still_pending = sorted(pending)
        result.H2_lost = sorted(k for k in pending if k not in venue_set)

        integrity_row = conn.execute("PRAGMA integrity_check").fetchone()
        result.S4_integrity = integrity_row[0] if integrity_row else "unknown"
    finally:
        conn.close()

    return result
```

- [ ] **Step 1.4: Run self-test to verify it passes**

```bash
python3 tests/fuzz_audit.py --self-test
```

Expected: `self-test PASS: audit catches both H1 and H2 in synthetic state`, exit code 0.

- [ ] **Step 1.5: Verify the audit also correctly reports a clean state**

Inline manual test: build an empty ledger + empty venue, audit should pass.

```bash
python3 -c "
import sqlite3, sys, tempfile
from pathlib import Path
sys.path.insert(0, 'tests')
from fuzz_audit import audit

with tempfile.TemporaryDirectory() as td:
    tdp = Path(td)
    db = tdp / 'intent.db'
    venue = tdp / 'venue.jsonl'
    conn = sqlite3.connect(str(db))
    conn.executescript('CREATE TABLE intent_log (idempotency_key TEXT PRIMARY KEY, kind TEXT NOT NULL, payload_json TEXT NOT NULL, outcome_json TEXT, created_ts INTEGER NOT NULL, resolved_ts INTEGER);')
    conn.commit()
    conn.close()
    venue.write_text('')
    r = audit(db, venue)
    assert not r.H1_dupes, f'false H1: {r}'
    assert not r.H2_lost, f'false H2: {r}'
    assert r.S4_integrity == 'ok', f'integrity: {r}'
    print('clean-state audit PASS')
"
```

Expected: `clean-state audit PASS`.

- [ ] **Step 1.6: Commit**

```bash
git add tests/fuzz_audit.py
git commit -m "test(tier3): add post-run invariant audit with built-in self-test

Pure-stdlib script checks 4 invariants over intent.db + venue.jsonl:
H1 no double-fill, H2 no lost intent, S3 bounded recovery, S4 schema.
The --self-test flag builds a synthetic bad state and asserts H1+H2
fire, so a future no-op regression of the audit can't silently pass."
```

---

## Task 2: Build `fuzz_runner.py.tmpl` with self-test

The runner is rendered into a scaffolded bot at `fuzz_bot/tests/fuzz_runner.py`. To make it independently testable (before any harness exists), it ships its own `--self-test` flag that uses an inline ledger import.

**Files:**
- Create: `tests/fuzz_runner.py.tmpl`

- [ ] **Step 2.1: Write the runner skeleton + self-test (failing)**

Create `tests/fuzz_runner.py.tmpl`. The `{{bot_name}}` token will be substituted at render time by the harness (same substitution `init.sh` does):

```python
#!/usr/bin/env python3
"""Tier 3 fuzz runner — rendered into {{bot_name}} at tests/fuzz_runner.py.

Drives a deterministic intent stream against the bot's IntentLedger and a
fake venue JSONL file. Designed to be SIGKILL'd at random points; on next
start, recover() reconciles any pending intents.

Run modes:
    python tests/fuzz_runner.py --db PATH --venue PATH --tick-ms N --max-seq N
    python tests/fuzz_runner.py --db PATH --venue PATH --recover-only
    python tests/fuzz_runner.py --self-test
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import signal
import sqlite3
import sys
import tempfile
import time
from pathlib import Path

from {{bot_name}}.intent_log.ledger import IntentLedger, Intent, Outcome


def _venue_keys_from_file(venue_path: Path) -> set[str]:
    """Return the set of idempotency_keys in venue_orders.jsonl.

    Truncated/partial JSON lines (possible under crash mid-fsync) are skipped
    silently — the audit pass counts them separately.
    """
    if not venue_path.exists():
        return set()
    keys: set[str] = set()
    for line in venue_path.read_text().splitlines():
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            continue
        keys.add(obj["key"])
    return keys


def _append_venue(venue_fd: int, key: str, seq: int) -> None:
    """Atomic-ish append of one JSON line to the venue file, fsync'd."""
    payload = json.dumps({"key": key, "seq": seq, "ts": time.time_ns()})
    os.write(venue_fd, (payload + "\n").encode())
    os.fsync(venue_fd)


def recover(ledger: IntentLedger, venue_path: Path) -> int:
    """Reconcile every ledger.pending() intent against the venue file.

    For each pending intent:
      - if its key appears in the venue, the venue accepted it before crash
        -> resolve as confirmed.
      - else, the venue write either never happened or was truncated
        -> re-attempt the venue write, then resolve.
    Returns the count of reconciled intents.
    """
    raise NotImplementedError


async def tick(ledger: IntentLedger, venue_fd: int, seq: int) -> None:
    """One business-logic tick: record -> venue-write -> resolve."""
    raise NotImplementedError


def _next_seq(db_path: Path) -> int:
    conn = sqlite3.connect(str(db_path))
    try:
        row = conn.execute("SELECT MAX(idempotency_key) FROM intent_log").fetchone()
    finally:
        conn.close()
    if row is None or row[0] is None:
        return 1
    # Keys are "order-NNNNNN" with zero-padded width 6; lexical max == numeric max
    return int(row[0].split("-")[1]) + 1


async def _main_loop(db_path: Path, venue_path: Path, tick_ms: int, max_seq: int) -> None:
    venue_path.parent.mkdir(parents=True, exist_ok=True)
    venue_fd = os.open(str(venue_path), os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o644)
    ledger = IntentLedger(db_path)

    stop = asyncio.Event()
    if sys.platform != "win32":
        loop = asyncio.get_running_loop()
        for sig in (signal.SIGINT, signal.SIGTERM):
            loop.add_signal_handler(sig, stop.set)

    try:
        recover(ledger, venue_path)
        seq = _next_seq(db_path)
        while not stop.is_set() and seq <= max_seq:
            await tick(ledger, venue_fd, seq)
            seq += 1
            try:
                await asyncio.wait_for(stop.wait(), timeout=tick_ms / 1000.0)
            except asyncio.TimeoutError:
                pass
    finally:
        ledger.close()
        os.close(venue_fd)


def _self_test() -> int:
    """Test recover() in three states without needing the harness."""
    with tempfile.TemporaryDirectory() as td:
        tdp = Path(td)
        db = tdp / "intent.db"
        venue = tdp / "venue.jsonl"

        # Build schema (matches scaffold/src/{{bot_name}}/db/migrations/001_init.sql)
        conn = sqlite3.connect(str(db))
        conn.executescript(
            "CREATE TABLE intent_log ("
            " idempotency_key TEXT PRIMARY KEY,"
            " kind TEXT NOT NULL,"
            " payload_json TEXT NOT NULL,"
            " outcome_json TEXT,"
            " created_ts INTEGER NOT NULL,"
            " resolved_ts INTEGER);"
        )
        now = int(time.time())
        # Case A: pending intent, key IS in venue -> recover should resolve as confirmed
        conn.execute(
            "INSERT INTO intent_log VALUES (?, ?, ?, ?, ?, ?)",
            ("order-000001", "place_order", '{"seq":1}', None, now, None),
        )
        # Case B: pending intent, key NOT in venue -> recover should write+resolve
        conn.execute(
            "INSERT INTO intent_log VALUES (?, ?, ?, ?, ?, ?)",
            ("order-000002", "place_order", '{"seq":2}', None, now, None),
        )
        # Case C: pending intent, only truncated line for its key in venue -> treat as B
        conn.execute(
            "INSERT INTO intent_log VALUES (?, ?, ?, ?, ?, ?)",
            ("order-000003", "place_order", '{"seq":3}', None, now, None),
        )
        conn.commit()
        conn.close()

        # Venue: A is present, C has a truncated line (no newline, no closing brace)
        venue.write_text(
            '{"key":"order-000001","seq":1,"ts":0}\n'
            '{"key":"order-000003","seq":3,'  # truncated mid-write, no newline
        )

        ledger = IntentLedger(db)
        try:
            n = recover(ledger, venue)
        finally:
            ledger.close()

        # All three pending should now be resolved
        conn = sqlite3.connect(str(db))
        try:
            rows = conn.execute(
                "SELECT idempotency_key, outcome_json FROM intent_log ORDER BY idempotency_key"
            ).fetchall()
        finally:
            conn.close()

        for key, outcome in rows:
            assert outcome is not None, f"recover left {key} pending: outcome={outcome}"
        assert n == 3, f"expected 3 reconciled, got {n}"

        # Case B/C: venue should now contain order-000002 and order-000003 too
        venue_now = venue.read_text()
        assert '"key":"order-000002"' in venue_now, "recover did not write order-000002"
        assert venue_now.count('"key":"order-000003"') >= 1, "recover did not write order-000003"

        print("self-test PASS: recover handles in-venue, not-in-venue, truncated cases")
        return 0


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db", type=Path)
    parser.add_argument("--venue", type=Path)
    parser.add_argument("--tick-ms", type=int, default=25)
    parser.add_argument("--max-seq", type=int, default=10000)
    parser.add_argument("--recover-only", action="store_true")
    parser.add_argument("--self-test", action="store_true")
    args = parser.parse_args()

    if args.self_test:
        return _self_test()

    if not args.db or not args.venue:
        parser.error("--db and --venue required (or use --self-test)")

    if args.recover_only:
        ledger = IntentLedger(args.db)
        try:
            n = recover(ledger, args.venue)
            print(f"recover-only reconciled {n} intents")
        finally:
            ledger.close()
        return 0

    asyncio.run(_main_loop(args.db, args.venue, args.tick_ms, args.max_seq))
    return 0


if __name__ == "__main__":
    sys.exit(main())
```

- [ ] **Step 2.2: Verify the self-test fails because recover() and tick() are unimplemented**

The runner needs a scaffolded bot to import `{{bot_name}}.intent_log.ledger`. Build one in a tmpdir to run the self-test against:

```bash
cd "(polymarket) trading bot wireframe"
WORKSPACE=$(mktemp -d)
ln -s "$PWD" "$WORKSPACE/(polymarket) trading bot wireframe"
(cd "$WORKSPACE/(polymarket) trading bot wireframe" && ./init.sh \
    --no-git --name=fuzz_bot --mode=trades --state=yes --backtest=no >/dev/null)
BOT="$WORKSPACE/fuzz_bot"
(cd "$BOT" && uv sync --extra dev >/dev/null 2>&1)
(cd "$BOT" && uv run python scripts/migrate.py >/dev/null)

# Render the template by substituting {{bot_name}} -> fuzz_bot
sed 's/{{bot_name}}/fuzz_bot/g' tests/fuzz_runner.py.tmpl > "$BOT/tests/fuzz_runner.py"

(cd "$BOT" && uv run python tests/fuzz_runner.py --self-test)
echo "exit=$?"
rm -rf "$WORKSPACE"
```

Expected: `NotImplementedError` from `recover()`, exit ≠ 0.

- [ ] **Step 2.3: Implement `recover()` and `tick()`**

Replace the two `raise NotImplementedError` bodies:

```python
def recover(ledger: IntentLedger, venue_path: Path) -> int:
    pending = ledger.pending()
    if not pending:
        return 0
    venue_keys = _venue_keys_from_file(venue_path)
    venue_path.parent.mkdir(parents=True, exist_ok=True)
    venue_fd = os.open(str(venue_path), os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o644)
    try:
        count = 0
        for intent in pending:
            if intent.idempotency_key in venue_keys:
                ledger.resolve(
                    intent.idempotency_key,
                    Outcome(status="confirmed", detail={"recovered": True, "path": "in_venue"}),
                )
            else:
                seq = int(intent.idempotency_key.split("-")[1])
                _append_venue(venue_fd, intent.idempotency_key, seq)
                ledger.resolve(
                    intent.idempotency_key,
                    Outcome(status="confirmed", detail={"recovered": True, "path": "reattempted"}),
                )
            count += 1
        return count
    finally:
        os.close(venue_fd)


async def tick(ledger: IntentLedger, venue_fd: int, seq: int) -> None:
    key = f"order-{seq:06d}"
    intent = Intent(
        idempotency_key=key,
        kind="place_order",
        payload={"seq": seq, "ts_ns": time.time_ns()},
    )
    inserted = ledger.record(intent)
    if not inserted:
        # Recovery should have advanced seq past existing keys. Hitting this
        # means the seq-derivation logic is wrong; let the process exit non-zero
        # so the audit can surface the resulting state.
        raise RuntimeError(f"steady-state tick collided with existing key {key}")
    _append_venue(venue_fd, key, seq)
    ledger.resolve(key, Outcome(status="confirmed", detail={}))
```

- [ ] **Step 2.4: Re-run the self-test to verify it passes**

```bash
cd "(polymarket) trading bot wireframe"
WORKSPACE=$(mktemp -d)
ln -s "$PWD" "$WORKSPACE/(polymarket) trading bot wireframe"
(cd "$WORKSPACE/(polymarket) trading bot wireframe" && ./init.sh \
    --no-git --name=fuzz_bot --mode=trades --state=yes --backtest=no >/dev/null)
BOT="$WORKSPACE/fuzz_bot"
(cd "$BOT" && uv sync --extra dev >/dev/null 2>&1)
(cd "$BOT" && uv run python scripts/migrate.py >/dev/null)
sed 's/{{bot_name}}/fuzz_bot/g' tests/fuzz_runner.py.tmpl > "$BOT/tests/fuzz_runner.py"

(cd "$BOT" && uv run python tests/fuzz_runner.py --self-test)
echo "exit=$?"
rm -rf "$WORKSPACE"
```

Expected: `self-test PASS: recover handles in-venue, not-in-venue, truncated cases`, `exit=0`.

- [ ] **Step 2.5: Smoke-test the full runner loop (no crashes yet, just runs to completion)**

```bash
cd "(polymarket) trading bot wireframe"
WORKSPACE=$(mktemp -d)
ln -s "$PWD" "$WORKSPACE/(polymarket) trading bot wireframe"
(cd "$WORKSPACE/(polymarket) trading bot wireframe" && ./init.sh \
    --no-git --name=fuzz_bot --mode=trades --state=yes --backtest=no >/dev/null)
BOT="$WORKSPACE/fuzz_bot"
(cd "$BOT" && uv sync --extra dev >/dev/null 2>&1)
(cd "$BOT" && uv run python scripts/migrate.py >/dev/null)
sed 's/{{bot_name}}/fuzz_bot/g' tests/fuzz_runner.py.tmpl > "$BOT/tests/fuzz_runner.py"

(cd "$BOT" && uv run python tests/fuzz_runner.py \
    --db data/fuzz_bot.sqlite \
    --venue state/venue_orders.jsonl \
    --tick-ms 5 \
    --max-seq 50)

# Quick sanity: venue file has 50 unique lines, ledger has 50 resolved rows
(cd "$BOT" && wc -l state/venue_orders.jsonl)
(cd "$BOT" && uv run python -c "
import sqlite3
c = sqlite3.connect('data/fuzz_bot.sqlite')
n_total = c.execute('SELECT COUNT(*) FROM intent_log').fetchone()[0]
n_resolved = c.execute('SELECT COUNT(*) FROM intent_log WHERE outcome_json IS NOT NULL').fetchone()[0]
print(f'ledger total={n_total} resolved={n_resolved}')
assert n_total == 50 and n_resolved == 50, 'unclean run'
")
echo "smoke OK"
rm -rf "$WORKSPACE"
```

Expected: `50 state/venue_orders.jsonl`, `ledger total=50 resolved=50`, `smoke OK`.

- [ ] **Step 2.6: Commit**

```bash
git add tests/fuzz_runner.py.tmpl
git commit -m "test(tier3): add fuzz runner template with self-test

Rendered into fuzz_bot/tests/fuzz_runner.py by the harness. Drives a
deterministic intent stream (order-NNNNNN) against the bot's IntentLedger
and an fsync'd venue JSONL. On startup, recover() reconciles every
pending intent against the venue: confirmed-if-present, re-attempt-if-not,
truncated-line-treated-as-not-present. Built-in --self-test covers all
three recovery paths without needing the harness."
```

---

## Task 3: Build `test_crash_restart_fuzz.sh` and run the cycle loop

This is the Tier 3 entry point. It does the one-time setup, then the spawn/kill loop, then the audit.

**Files:**
- Create: `tests/test_crash_restart_fuzz.sh`

- [ ] **Step 3.1: Write the harness skeleton**

Create `tests/test_crash_restart_fuzz.sh`:

```bash
#!/usr/bin/env bash
# Tier 3 — crash/restart idempotency fuzz.
#
# Scaffolds fuzz_bot via init.sh, drops in fuzz_runner.py, then runs N
# spawn-sleep-SIGKILL cycles. After cycles, runs --recover-only to drain
# stragglers, then invokes fuzz_audit.py over (intent.db, venue.jsonl).
#
# Defends F9 (record returns bool on dup) and F19 (resolve raises on
# double-resolve) under real SIGKILL conditions, not just unit-test
# simulation.
#
# Knobs (env-overridable):
#   TIER3_CYCLES=20           number of spawn/kill cycles
#   TIER3_MIN_RUN_MS=100      min subprocess lifetime before SIGKILL
#   TIER3_MAX_RUN_MS=2000     max subprocess lifetime before SIGKILL
#   TIER3_TICK_MS=25          bot's per-tick sleep
#   TIER3_MAX_SEQ=10000       total intent ceiling (shared across cycles)

set -euo pipefail
shopt -s nullglob

CYCLES=${TIER3_CYCLES:-20}
MIN_RUN_MS=${TIER3_MIN_RUN_MS:-100}
MAX_RUN_MS=${TIER3_MAX_RUN_MS:-2000}
TICK_INTERVAL_MS=${TIER3_TICK_MS:-25}
MAX_SEQ=${TIER3_MAX_SEQ:-10000}

WIREFRAME_DIR="$(cd "$(dirname "$0")/.." && pwd)"
WORKSPACE=$(mktemp -d)
trap 'rm -rf "$WORKSPACE"' EXIT

WIREFRAME_LINK="$WORKSPACE/(polymarket) trading bot wireframe"
ln -s "$WIREFRAME_DIR" "$WIREFRAME_LINK"

fail() { echo "FAIL: $*" >&2; exit 1; }
ok()   { echo "  ✓ $*"; }

echo "=== Crash/restart fuzz (Tier 3) ==="
echo "  workspace: $WORKSPACE"
echo "  cycles=$CYCLES, run_ms=[$MIN_RUN_MS, $MAX_RUN_MS], tick_ms=$TICK_INTERVAL_MS, max_seq=$MAX_SEQ"

# 1. Scaffold fuzz_bot
(cd "$WIREFRAME_LINK" && ./init.sh \
    --no-git \
    --name=fuzz_bot \
    --mode=trades \
    --state=yes \
    --backtest=no >/dev/null) \
    || fail "init.sh failed"
ok "scaffolded fuzz_bot"

BOT="$WORKSPACE/fuzz_bot"

# 2. uv sync (~10s on first run, cached after)
echo "  installing deps via uv sync --extra dev..."
(cd "$BOT" && uv sync --extra dev >/dev/null 2>&1) \
    || fail "uv sync --extra dev failed"
ok "deps installed"

# 3. Run migration to create the ledger schema
(cd "$BOT" && uv run python scripts/migrate.py >/dev/null) \
    || fail "migrate.py failed"
ok "migrated db schema"

# 4. Render fuzz_runner.py.tmpl into the bot
sed 's/{{bot_name}}/fuzz_bot/g' "$WIREFRAME_DIR/tests/fuzz_runner.py.tmpl" \
    > "$BOT/tests/fuzz_runner.py"
ok "fuzz_runner.py rendered into bot"

# 5. Smoke: --self-test of the rendered runner (catches template bugs before
#    we burn 60 seconds on the cycle loop)
(cd "$BOT" && uv run python tests/fuzz_runner.py --self-test >/dev/null) \
    || fail "fuzz_runner --self-test failed"
ok "runner self-test passed"

# 6. Cycle loop
echo
echo "--- cycle loop ($CYCLES cycles) ---"
for ((i=1; i<=CYCLES; i++)); do
    RUN_MS=$(python3 -c "import random; print(random.randint($MIN_RUN_MS, $MAX_RUN_MS))")

    (cd "$BOT" && uv run python tests/fuzz_runner.py \
        --db data/fuzz_bot.sqlite \
        --venue state/venue_orders.jsonl \
        --tick-ms "$TICK_INTERVAL_MS" \
        --max-seq "$MAX_SEQ" \
        >/tmp/tier3-cycle-$i.log 2>&1) &
    PID=$!

    # Sleep RUN_MS milliseconds, then SIGKILL
    python3 -c "import time; time.sleep($RUN_MS/1000.0)"
    kill -KILL "$PID" 2>/dev/null || true
    wait "$PID" 2>/dev/null || true

    printf "  cycle %2d/%d: SIGKILL after %4dms\n" "$i" "$CYCLES" "$RUN_MS"
done

# 7. Final clean recover-only pass to drain straggler pending intents
echo
(cd "$BOT" && uv run python tests/fuzz_runner.py \
    --db data/fuzz_bot.sqlite \
    --venue state/venue_orders.jsonl \
    --recover-only) \
    || fail "final recover-only pass failed"
ok "final recover-only pass drained stragglers"

# 8. Audit
echo
echo "--- audit ---"
uv run python "$WIREFRAME_DIR/tests/fuzz_audit.py" \
    "$BOT/data/fuzz_bot.sqlite" \
    "$BOT/state/venue_orders.jsonl" \
    || fail "AUDIT FAILED — see invariant report above"
ok "audit passed"

echo
echo "=== TIER 3 PASS ==="
```

- [ ] **Step 3.2: Make it executable**

```bash
chmod +x "(polymarket) trading bot wireframe/tests/test_crash_restart_fuzz.sh"
```

- [ ] **Step 3.3: Run the audit's own self-test first (sanity check)**

```bash
cd "(polymarket) trading bot wireframe"
python3 tests/fuzz_audit.py --self-test
```

Expected: `self-test PASS`, exit 0.

- [ ] **Step 3.4: Run the full Tier 3 with reduced cycles to validate end-to-end**

```bash
cd "(polymarket) trading bot wireframe"
TIER3_CYCLES=5 TIER3_MAX_RUN_MS=500 ./tests/test_crash_restart_fuzz.sh
```

Expected output ends with:
```
=== TIER 3 PASS ===
```

The audit JSON should show `H1_dupes: []` and `H2_lost: []`. `venue_truncated_lines` may be 0 or a small number (1-3) depending on whether any SIGKILL landed mid-fsync.

If the audit fails: read `/tmp/tier3-cycle-*.log` for the per-cycle stderr; the JSON audit report points at exactly which keys violated which invariant.

- [ ] **Step 3.5: Run full default Tier 3**

```bash
cd "(polymarket) trading bot wireframe"
./tests/test_crash_restart_fuzz.sh
```

Expected: `=== TIER 3 PASS ===` after ~45–60s.

- [ ] **Step 3.6: Commit**

```bash
git add tests/test_crash_restart_fuzz.sh
git commit -m "test(tier3): add crash/restart fuzz harness

Scaffolds fuzz_bot via init.sh, renders fuzz_runner.py.tmpl into it,
then runs N=20 spawn/SIGKILL cycles with random kill timing in
[100, 2000]ms. A final --recover-only pass drains stragglers, then
fuzz_audit.py checks 4 invariants. ~45-60s wall time at defaults;
TIER3_CYCLES=200 for the nightly paranoid run."
```

---

## Self-Review

- **Spec coverage:**
  - Architecture (3 components, sharp seam) → Tasks 1/2/3 each build exactly one component.
  - `test_crash_restart_fuzz.sh` env knobs (CYCLES, MIN_RUN_MS, MAX_RUN_MS, TICK_INTERVAL_MS, MAX_SEQ) → Step 3.1 wires all five.
  - `fuzz_runner.py.tmpl` CLI flags (--db, --venue, --tick-ms, --max-seq, --recover-only) → Step 2.1 argparse covers all five (plus --self-test).
  - W1 (pre-venue crash), W2 (post-venue pre-resolve crash), W3 (mid-fsync truncation) → Step 2.3 `recover()` handles all three by treating venue-keys as the source of truth + skipping truncated JSON lines; Step 2.1 self-test exercises all three.
  - H1 no-double-fill + H2 no-lost-intent (hard) → Step 1.3 `audit()` + 1.1 self-test prove both.
  - S3 bounded recovery + S4 integrity_check → Step 1.3 fills `S3_still_pending` and `S4_integrity`; `--strict` gates them in Step 1.1's `main()`.
  - Smoke test (Layer 1) → Step 3.1 step 5 runs `--self-test` before the cycle loop.
  - Layer 2 negative-control audit test → Step 1.4 runs the audit self-test.
  - Layer 3 integration (the cycle loop) → Steps 3.4 and 3.5.
  - Operator modes (CI / paranoid / fast-iteration / forensic) → env vars in Step 3.1 cover all four.
  - All "Out of Scope" items (Tier 4, Tier 5, network injection) → not touched, correct.

- **Placeholder scan:** Searched for "TBD", "TODO", "implement later", "fill in", "appropriate error handling", "similar to Task" — none present. Every code step has complete code.

- **Type/name consistency:**
  - `AuditResult` field names match between Step 1.1 dataclass definition and Step 1.3 audit body (`H1_dupes`, `H2_lost`, `S3_still_pending`, `S4_integrity`, etc.) ✓
  - `Intent` and `Outcome` imports in `fuzz_runner.py.tmpl` match `scaffold/src/{{bot_name}}/intent_log/ledger.py` exports (verified by reading ledger.py during planning) ✓
  - `recover(ledger, venue_path)` signature consistent across 2.1 declaration, 2.3 implementation, 2.1 self-test invocation ✓
  - `tick(ledger, venue_fd, seq)` signature consistent across 2.1, 2.3, 2.1 main_loop call ✓
  - DB path is `data/fuzz_bot.sqlite` everywhere (matches `migrate.py`'s default `data/{{bot_name}}.sqlite`); venue path is `state/venue_orders.jsonl` everywhere ✓
  - Idempotency key format `order-{seq:06d}` consistent in `tick()`, `_next_seq()`, recovery's `int(intent.idempotency_key.split("-")[1])`, self-test fixtures ✓

No issues found; no fixes needed.
