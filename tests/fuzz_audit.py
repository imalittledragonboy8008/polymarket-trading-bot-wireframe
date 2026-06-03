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
