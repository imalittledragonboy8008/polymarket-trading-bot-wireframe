#!/usr/bin/env python3
"""Prune old rows from the bot's sqlite db.

Usage:
    ./scripts/prune.py --older-than 30d [--dry-run] [--db-path data/{{bot_name}}.sqlite]

Currently prunes:
    intent_log: rows where outcome_json IS NOT NULL AND resolved_ts < cutoff
"""

from __future__ import annotations

import argparse
import re
import sqlite3
import sys
import time
from pathlib import Path


def _parse_duration(s: str) -> int:
    m = re.match(r"^(\d+)([dh])$", s)
    if not m:
        raise argparse.ArgumentTypeError(
            f"duration must look like '30d' or '12h', got {s!r}"
        )
    n, unit = int(m.group(1)), m.group(2)
    return n * (86400 if unit == "d" else 3600)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--older-than", required=True, type=_parse_duration,
        help="e.g. 30d, 12h",
    )
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--db-path", default="data/{{bot_name}}.sqlite")
    args = parser.parse_args()

    cutoff = int(time.time()) - args.older_than
    db_path = Path(args.db_path)
    if not db_path.is_file():
        print(f"no db at {db_path}", file=sys.stderr)
        return 0

    conn = sqlite3.connect(str(db_path))
    try:
        n = conn.execute(
            "SELECT COUNT(*) FROM intent_log "
            "WHERE outcome_json IS NOT NULL AND resolved_ts < ?",
            (cutoff,),
        ).fetchone()[0]

        if args.dry_run:
            print(f"would delete {n} resolved intents older than {args.older_than}s")
        else:
            conn.execute(
                "DELETE FROM intent_log "
                "WHERE outcome_json IS NOT NULL AND resolved_ts < ?",
                (cutoff,),
            )
            conn.commit()
            print(f"deleted {n} resolved intents")
        return 0
    finally:
        conn.close()


if __name__ == "__main__":
    raise SystemExit(main())
