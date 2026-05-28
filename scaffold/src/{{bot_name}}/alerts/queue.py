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

from {{bot_name}}.alerts.telegram import TelegramSender


@dataclass(frozen=True)
class Alert:
    event: str
    payload: dict[str, Any]


def _format(alert: Alert) -> str:
    return f"[{alert.event}]\n{json.dumps(alert.payload, indent=2, sort_keys=True)}"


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
        # Allow any in-flight alerts to flush.
        await self._queue.join()
        self._worker.cancel()
        try:
            await self._worker
        except asyncio.CancelledError:
            pass
        self._worker = None

    async def _drain(self) -> None:
        while True:
            alert = await self._queue.get()
            try:
                await self._sender.send(_format(alert))
            except Exception:
                # Never crash the alert worker — drop and continue.
                pass
            finally:
                self._queue.task_done()
