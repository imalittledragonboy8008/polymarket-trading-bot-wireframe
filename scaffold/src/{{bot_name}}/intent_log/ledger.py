"""SQLite-backed intent log.

Every order-placing intent is recorded BEFORE the network call:
    1. Strategy generates intent + deterministic idempotency key
    2. ledger.record(intent) inserts row with outcome=NULL
    3. Venue call executes
    4. ledger.resolve(key, outcome=...) updates the row

On crash + restart, the supervisor queries ledger.pending() to find intents
that may have placed but never recorded an outcome. Each pending intent is
then reconciled against the venue.
"""

from __future__ import annotations

import json
import sqlite3
import threading
import time
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any


@dataclass(frozen=True)
class Intent:
    idempotency_key: str
    kind: str                 # e.g. "place_order", "cancel_order"
    payload: dict[str, Any]   # opaque JSON-serialisable body


@dataclass(frozen=True)
class Outcome:
    status: str               # "confirmed" | "failed" | "rejected"
    detail: dict[str, Any]


class IntentNotFoundError(KeyError):
    pass


class IntentAlreadyResolvedError(RuntimeError):
    """Raised when resolve() is called on an intent that already has an outcome.

    Callers must treat this as a correctness bug — double-resolving an intent
    means the venue may have been called twice, and the second outcome would
    otherwise silently overwrite the first.
    """


# NOTE: Schema is owned by db/migrations/001_init.sql. The ledger no longer
# creates tables on the fly — that hid schema drift between the migration
# file and the runtime path. Callers MUST run `python scripts/migrate.py`
# before constructing an IntentLedger. The constant below is kept only as a
# reference docstring; do not use it to materialise tables.
_SCHEMA_REFERENCE = """
CREATE TABLE intent_log (
    idempotency_key TEXT PRIMARY KEY,
    kind            TEXT NOT NULL,
    payload_json    TEXT NOT NULL,
    outcome_json    TEXT,
    created_ts      INTEGER NOT NULL,
    resolved_ts     INTEGER
);
CREATE INDEX idx_intent_pending
    ON intent_log (created_ts) WHERE outcome_json IS NULL;
"""


class IntentLedger:
    def __init__(self, db_path: Path | str) -> None:
        # check_same_thread=False lets the supervisor (asyncio) and the
        # reconciler (background thread) share one connection. We pair it
        # with self._lock around every mutation to keep writes serialised.
        self._conn = sqlite3.connect(str(db_path), check_same_thread=False)
        # WAL gives us concurrent readers + a single writer without locking
        # the entire database file on each commit.
        self._conn.execute("PRAGMA journal_mode=WAL")
        self._lock = threading.Lock()

        # Schema is owned by db/migrations/001_init.sql. Fail fast and loud
        # if migrations have not been run rather than silently creating an
        # empty table that drifts from the migration source of truth.
        row = self._conn.execute(
            "SELECT name FROM sqlite_master "
            "WHERE type='table' AND name='intent_log'"
        ).fetchone()
        if row is None:
            raise RuntimeError(
                "intent_log table missing — run `python scripts/migrate.py` first"
            )

    def record(self, intent: Intent) -> bool:
        """Record an intent. Returns True if newly inserted, False if a row
        with this idempotency_key already exists.

        CONTRACT: callers MUST check the return value. A False means the
        intent was already recorded earlier (possibly by a prior crash) and
        the venue call MUST NOT be re-executed; reconcile via the venue
        instead to recover the original outcome.
        """
        with self._lock:
            cur = self._conn.execute(
                "INSERT OR IGNORE INTO intent_log "
                "(idempotency_key, kind, payload_json, created_ts) VALUES (?, ?, ?, ?)",
                (
                    intent.idempotency_key,
                    intent.kind,
                    json.dumps(intent.payload, sort_keys=True),
                    int(time.time()),
                ),
            )
            inserted = cur.rowcount > 0
            self._conn.commit()
            return inserted

    def resolve(self, idempotency_key: str, outcome: Outcome) -> None:
        with self._lock:
            # Conditional update: only resolve rows that have no outcome yet.
            # This prevents a double-resolve from silently overwriting the
            # first outcome (which is the canonical one).
            cur = self._conn.execute(
                "UPDATE intent_log SET outcome_json = ?, resolved_ts = ? "
                "WHERE idempotency_key = ? AND outcome_json IS NULL",
                (
                    json.dumps(asdict(outcome), sort_keys=True),
                    int(time.time()),
                    idempotency_key,
                ),
            )
            if cur.rowcount == 0:
                # Disambiguate: is the row missing entirely, or already resolved?
                existing = self._conn.execute(
                    "SELECT outcome_json FROM intent_log WHERE idempotency_key = ?",
                    (idempotency_key,),
                ).fetchone()
                if existing is None:
                    raise IntentNotFoundError(idempotency_key)
                raise IntentAlreadyResolvedError(idempotency_key)
            self._conn.commit()

    def pending(self) -> list[Intent]:
        rows = self._conn.execute(
            "SELECT idempotency_key, kind, payload_json FROM intent_log "
            "WHERE outcome_json IS NULL ORDER BY created_ts"
        ).fetchall()
        return [Intent(k, kind, json.loads(p)) for (k, kind, p) in rows]

    def close(self) -> None:
        with self._lock:
            self._conn.close()
