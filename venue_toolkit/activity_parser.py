"""Polymarket Activity row parser, tolerant of upstream SDK gaps.

Mitigates: project_copytrader_sdk_referral_reward
    The polymarket_apis Activity model omits the REFERRAL_REWARD type.
    Calling the SDK's parser on a batch containing one such row raises
    and discards the *entire batch*, causing transient per-wallet blackout.

Workaround: parse rows individually, skipping (and logging) any row whose
`type` field is unknown. Returns a partial result rather than failing whole.

Port note: copy the exact set of known types + canonical fields from
copytraderv1/src/copytrader/polymarket/ (search for REFERRAL_REWARD).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class ParsedActivity:
    type: str
    raw: dict[str, Any]


@dataclass(frozen=True)
class ActivityBatch:
    parsed: list[ParsedActivity]
    skipped_types: list[str]


# Add types here as they're observed. REFERRAL_REWARD was added explicitly
# to defend against the upstream SDK parse bug (polymarket_apis omits
# REFERRAL_REWARD from its Activity model and raises on the whole batch
# when one appears). By recognizing it here we preserve the rest of the
# batch and surface the row downstream for handling/ignoring.
_KNOWN_TYPES = {
    "TRADE",
    "REWARD",
    "REDEEM",
    "MERGE",
    "SPLIT",
    "CONVERSION",
    "REFERRAL_REWARD",
}


def parse_batch(rows: list[dict[str, Any]]) -> ActivityBatch:
    parsed: list[ParsedActivity] = []
    skipped: list[str] = []
    for row in rows:
        t = row.get("type")
        if t is None:
            logger.warning("activity.missing_type row_keys=%s", list(row.keys()))
            skipped.append("<missing type>")
            continue
        if t not in _KNOWN_TYPES:
            logger.warning("activity.unknown_type activity_type=%s", t)
            skipped.append(t)
            continue
        parsed.append(ParsedActivity(type=t, raw=row))
    return ActivityBatch(parsed=parsed, skipped_types=skipped)
