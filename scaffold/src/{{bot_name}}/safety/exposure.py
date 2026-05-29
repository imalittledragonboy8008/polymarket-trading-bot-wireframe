"""Position-size and daily-loss caps.

The supervisor calls `check()` before every order-placing intent.
A breach raises ExposureBreachError; callers are expected to:
    1. Drop safety mode to OBSERVE (via safety.mode.transition)
    2. Emit a safety.exposure.breach alert
    3. Cancel in-flight intents
    4. Continue running in OBSERVE until operator re-arms
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class ExposureSnapshot:
    current_position_abs: float
    realised_pnl_today: float
    unrealised_pnl: float


class ExposureBreachError(RuntimeError):
    def __init__(self, reason: str, snapshot: ExposureSnapshot) -> None:
        super().__init__(reason)
        self.snapshot = snapshot
        self.reason = reason


class ExposureGuard:
    def __init__(self, max_position: float, max_loss_per_day: float) -> None:
        if max_position < 0:
            raise ValueError("max_position must be >= 0")
        if max_loss_per_day < 0:
            raise ValueError("max_loss_per_day must be >= 0")
        self.max_position = max_position
        self.max_loss_per_day = max_loss_per_day

    def check(self, snapshot: ExposureSnapshot) -> None:
        """Raise ExposureBreachError if either cap is breached.

        Cap semantics: a cap of 0 means "no position / no loss permitted at
        all" (safe-fail default). To disable a cap, the caller must currently
        pass a very large number; sentinel-based disabling is intentionally
        not supported here so that misconfigured zeros do not silently
        unlock the bot.
        """
        if snapshot.current_position_abs > self.max_position:
            raise ExposureBreachError(
                f"position {snapshot.current_position_abs} > cap {self.max_position}",
                snapshot,
            )
        loss = -(snapshot.realised_pnl_today + snapshot.unrealised_pnl)
        if loss > self.max_loss_per_day:
            raise ExposureBreachError(
                f"loss {loss:.2f} > cap {self.max_loss_per_day:.2f}",
                snapshot,
            )
