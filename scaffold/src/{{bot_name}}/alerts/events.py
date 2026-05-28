"""Stable event-name constants for alerts.

Convention: event.name.signal — hierarchical, dotted, never reformatted.
Tests pin these strings so renaming is a deliberate breaking change.
"""

from __future__ import annotations


class EVENT:
    SAFETY_MODE_CHANGED = "safety.mode.changed"
    SAFETY_EXPOSURE_BREACH = "safety.exposure.breach"
    SAFETY_KILLSWITCH_TRIGGERED = "safety.killswitch.triggered"

    SUPERVISOR_STARTED = "supervisor.started"
    SUPERVISOR_STOPPING = "supervisor.stopping"
    SUPERVISOR_STALLED = "supervisor.stalled"

    VENUE_WS_FALLBACK = "venue.ws.fallback"
    VENUE_ACTIVITY_PARSE_ERROR = "venue.activity.parse_error"
    VENUE_RECONCILE_DRIFT = "venue.reconcile.drift"

    INTENT_PLACED = "intent.placed"
    INTENT_RESOLVED = "intent.resolved"
    INTENT_REJECTED = "intent.rejected"
