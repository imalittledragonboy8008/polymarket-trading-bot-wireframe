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


_SCHEMA = """
CREATE TABLE IF NOT EXISTS intent_log (
    idempotency_key TEXT PRIMARY KEY,
    kind            TEXT NOT NULL,
    payload_json    TEXT NOT NULL,
    outcome_json    TEXT,
    created_ts      INTEGER NOT NULL,
    resolved_ts     INTEGER
);
CREATE INDEX IF NOT EXISTS idx_intent_pending
    ON intent_log (created_ts) WHERE outcome_json IS NULL;
"""


class IntentLedger:
    def __init__(self, db_path: Path | str) -> None:
        self._conn = sqlite3.connect(str(db_path))
        self._conn.executescript(_SCHEMA)
        self._conn.commit()

    def record(self, intent: Intent) -> None:
        self._conn.execute(
            "INSERT OR IGNORE INTO intent_log "
            "(idempotency_key, kind, payload_json, created_ts) VALUES (?, ?, ?, ?)",
            (
                intent.idempotency_key,
                intent.kind,
                json.dumps(intent.payload, sort_keys=True),
                int(time.time()),
            ),
        )
        self._conn.commit()

    def resolve(self, idempotency_key: str, outcome: Outcome) -> None:
        cur = self._conn.execute(
            "UPDATE intent_log SET outcome_json = ?, resolved_ts = ? "
            "WHERE idempotency_key = ?",
            (
                json.dumps(asdict(outcome), sort_keys=True),
                int(time.time()),
                idempotency_key,
            ),
        )
        if cur.rowcount == 0:
            raise IntentNotFoundError(idempotency_key)
        self._conn.commit()

    def pending(self) -> list[Intent]:
        rows = self._conn.execute(
            "SELECT idempotency_key, kind, payload_json FROM intent_log "
            "WHERE outcome_json IS NULL ORDER BY created_ts"
        ).fetchall()
        return [Intent(k, kind, json.loads(p)) for (k, kind, p) in rows]

    def close(self) -> None:
        self._conn.close()
