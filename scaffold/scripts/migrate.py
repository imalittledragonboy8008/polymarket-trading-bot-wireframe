#!/usr/bin/env python3
"""Apply pending SQL migrations to the bot's sqlite db.

Migrations are numbered files in src/{{bot_name}}/db/migrations/NNN_*.sql.
Applied filenames are tracked in the _migrations table; each file is applied
at most once. Re-running this script is safe.

Usage:
    ./scripts/migrate.py [--db-path data/{{bot_name}}.sqlite]
"""

from __future__ import annotations

import argparse
import sqlite3
import sys
import time
from pathlib import Path


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--db-path",
        default="data/{{bot_name}}.sqlite",
        help="Path to the sqlite database",
    )
    args = parser.parse_args()

    project_root = Path(__file__).resolve().parent.parent
    migrations_dir = project_root / "src" / "{{bot_name}}" / "db" / "migrations"
    db_path = Path(args.db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)

    conn = sqlite3.connect(str(db_path))
    try:
        conn.executescript(
            "CREATE TABLE IF NOT EXISTS _migrations "
            "(filename TEXT PRIMARY KEY, applied_ts INTEGER NOT NULL);"
        )
        applied = {
            row[0]
            for row in conn.execute("SELECT filename FROM _migrations").fetchall()
        }
        files = sorted(p for p in migrations_dir.glob("*.sql"))

        for f in files:
            if f.name in applied:
                continue
            print(f"applying {f.name}", file=sys.stderr)
            # Apply migration SQL and bookkeeping insert in a single transaction
            # so a partial failure leaves _migrations consistent with the schema.
            # We split statements manually because conn.executescript() implicitly
            # commits, which would defeat the atomicity we want here.
            sql = f.read_text()
            conn.execute("BEGIN")
            try:
                for stmt in [s.strip() for s in sql.split(";") if s.strip()]:
                    conn.execute(stmt)
                conn.execute(
                    "INSERT INTO _migrations (filename, applied_ts) VALUES (?, ?)",
                    (f.name, int(time.time())),
                )
                conn.execute("COMMIT")
            except Exception:
                conn.execute("ROLLBACK")
                raise

        print(f"OK: {len(files)} migrations on disk, {len(applied)} previously applied")
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
