"""Shared liveness state.

The supervisor calls `beacon.tick()` once per loop iteration. The health
endpoint reads `beacon.seconds_since_last_tick()` and returns 200 if it's
within the configured threshold.

This is a tiny stateful object passed by reference — not a singleton.
"""

from __future__ import annotations

import time
from dataclasses import dataclass, field


@dataclass
class Beacon:
    last_tick_ts: float = field(default_factory=time.monotonic)

    def tick(self) -> None:
        self.last_tick_ts = time.monotonic()

    def seconds_since_last_tick(self) -> float:
        return time.monotonic() - self.last_tick_ts
