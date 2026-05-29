"""Safety mode enum and transition rules.

OBSERVE      — bot runs, polls venue, never places or quotes orders
QUOTE_ONLY   — bot may post quotes (MM) or armed-orders that don't execute
ARMED        — bot may place real orders, but operator hasn't given final unlock
LIVE         — bot trades real money

Transitions are deliberately gated: you can only step up one level at a time
(OBSERVE -> QUOTE_ONLY -> ARMED -> LIVE), and any breach drops you straight
back to OBSERVE.
"""

from __future__ import annotations

from enum import Enum


class Mode(str, Enum):
    OBSERVE = "OBSERVE"
    QUOTE_ONLY = "QUOTE_ONLY"
    ARMED = "ARMED"
    LIVE = "LIVE"


class ModeTransitionError(RuntimeError):
    pass


_ORDER = [Mode.OBSERVE, Mode.QUOTE_ONLY, Mode.ARMED, Mode.LIVE]


def can_transition(current: Mode, target: Mode) -> bool:
    """Allowed: same mode (no-op), one step up, or any step down to OBSERVE."""
    if target == current:
        # Idempotent: re-arming to the current mode is a no-op, not an error.
        return True
    if target == Mode.OBSERVE:
        return True
    ci = _ORDER.index(current)
    ti = _ORDER.index(target)
    return ti == ci + 1


def transition(current: Mode, target: Mode) -> Mode:
    if not can_transition(current, target):
        raise ModeTransitionError(
            f"Illegal transition {current.value} -> {target.value}; "
            f"only single-step-up or drop-to-OBSERVE permitted"
        )
    return target
