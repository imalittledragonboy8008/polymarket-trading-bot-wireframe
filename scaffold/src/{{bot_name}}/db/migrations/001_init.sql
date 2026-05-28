-- 001_init.sql — initial schema for {{bot_name}}
-- Applied by scripts/migrate.py. Idempotent (CREATE IF NOT EXISTS).

CREATE TABLE IF NOT EXISTS _migrations (
    filename TEXT PRIMARY KEY,
    applied_ts INTEGER NOT NULL
);

-- intent_log table (mirrors what IntentLedger expects)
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
