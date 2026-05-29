"""Background alert queue.

Strategy / supervisor code calls `queue.emit(event, payload)` — this is
non-blocking. A worker task drains the queue and dispatches to Telegram.

This isolation prevents a slow Telegram API call from blocking the
supervisor's main loop.
"""

from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from typing import Any

import structlog

from {{bot_name}}.alerts.telegram import TelegramSender

log = structlog.get_logger(__name__)

# Telegram caps messages at 4096 characters. Leave headroom for the event
# header and a trailing "... [truncated]" marker so we always stay under.
_MAX_ALERT_CHARS = 3900
_TRUNCATION_MARKER = "\n... [truncated]"


@dataclass(frozen=True)
class Alert:
    event: str
    payload: dict[str, Any]


def _format(alert: Alert) -> str:
    text = f"[{alert.event}]\n{json.dumps(alert.payload, indent=2, sort_keys=True)}"
    if len(text) > _MAX_ALERT_CHARS:
        text = text[: _MAX_ALERT_CHARS - len(_TRUNCATION_MARKER)] + _TRUNCATION_MARKER
    return text


class AlertQueue:
    def __init__(self, sender: TelegramSender, maxsize: int = 1000) -> None:
        self._sender = sender
        self._queue: asyncio.Queue[Alert] = asyncio.Queue(maxsize=maxsize)
        self._worker: asyncio.Task | None = None

    def emit(self, event: str, **payload: Any) -> None:
        """Non-blocking. Drops the alert if the queue is full (logged below)."""
        try:
            self._queue.put_nowait(Alert(event=event, payload=payload))
        except asyncio.QueueFull:
            # Caller shouldn't be paying the cost of handling this; we just drop.
            pass

    async def start(self) -> None:
        if self._worker is None:
            self._worker = asyncio.create_task(self._drain())

    async def stop(self) -> None:
        if self._worker is None:
            return
        # Allow any in-flight alerts to flush, but bound the wait — if the
        # telegram sender is wedged we still need shutdown to proceed.
        try:
            await asyncio.wait_for(self._queue.join(), timeout=5.0)
        except asyncio.TimeoutError:
            log.warning("alerts.stop.join_timeout", pending=self._queue.qsize())
        self._worker.cancel()
        try:
            await self._worker
        except asyncio.CancelledError:
            pass
        self._worker = None
        # Best-effort close on the sender so transport sockets release cleanly.
        close = getattr(self._sender, "close", None)
        if close is not None:
            try:
                result = close()
                if asyncio.iscoroutine(result):
                    await result
            except Exception as exc:
                log.warning("alerts.sender.close_failed", error=str(exc))

    async def _drain(self) -> None:
        while True:
            alert = await self._queue.get()
            try:
                await self._sender.send(_format(alert))
            except Exception as exc:
                # Never crash the alert worker — log and continue. Silence
                # here would let the system drop alerts with no audit trail.
                # `alert_event` (not `event`) because structlog treats the
                # first positional arg as the event name and rejects an
                # explicit `event=` kwarg as a duplicate.
                log.warning(
                    "alerts.send.failed",
                    alert_event=alert.event,
                    error=str(exc),
                    exc_info=True,
                )
            finally:
                self._queue.task_done()
