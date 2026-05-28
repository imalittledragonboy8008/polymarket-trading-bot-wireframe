"""Structured logging setup for {{bot_name}}.

Convention: every log call uses a stable hierarchical event name.
    log.info("order.placed", market_id=..., size=...)
    log.warning("venue.ws.fallback", reason=...)
    log.error("venue.activity.parse_error", row=...)

The `.signal` suffix is reserved for terminal/diagnostic markers:
    log.info("leaderboard.refresh.no_pnl_signal", wallet=...)
"""

from __future__ import annotations

import logging
import sys

import structlog


def setup_logging(level: str = "INFO") -> None:
    """Configure structlog to emit JSON to stdout, plus stdlib bridge."""
    logging.basicConfig(
        format="%(message)s",
        stream=sys.stdout,
        level=getattr(logging, level.upper()),
    )

    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(
            getattr(logging, level.upper())
        ),
        context_class=dict,
        logger_factory=structlog.PrintLoggerFactory(),
        cache_logger_on_first_use=True,
    )

    structlog.contextvars.bind_contextvars(bot="{{bot_name}}")


def get_logger(name: str | None = None) -> structlog.BoundLogger:
    return structlog.get_logger(name or "{{bot_name}}")
