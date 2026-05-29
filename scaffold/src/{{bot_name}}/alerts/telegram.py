"""Telegram client wrapper. The AlertQueue calls into this."""

from __future__ import annotations

import asyncio
from typing import Any, Protocol

# Telegram's API limit is 4096 chars; we cap a little lower to leave room
# for headers / footers that callers may prepend.
_MAX_TELEGRAM_CHARS = 3900
_TRUNCATION_MARKER = "\n... [truncated]"

# Per-send network timeout. Without this a wedged Telegram API call would
# block the AlertQueue worker indefinitely.
_DEFAULT_SEND_TIMEOUT_S = 10.0


class TelegramSender(Protocol):
    async def send(self, text: str) -> None: ...


class TelegramClient:
    """Reusable Telegram client.

    Bot construction is lazy + cached so we don't pay HTTP-client setup costs
    on every send. AlertQueue.stop() should call .close() to release the
    underlying HTTP transport.
    """

    def __init__(
        self,
        bot_token: str,
        chat_id: str,
        enabled: bool = True,
        send_timeout_s: float = _DEFAULT_SEND_TIMEOUT_S,
    ) -> None:
        self.bot_token = bot_token
        self.chat_id = chat_id
        self.enabled = enabled
        self.send_timeout_s = send_timeout_s
        self._bot: Any | None = None

    def _get_bot(self) -> Any:
        if self._bot is None:
            # Lazy import so tests + observer bots don't pay the import cost.
            from telegram import Bot

            self._bot = Bot(token=self.bot_token)
        return self._bot

    async def send(self, text: str) -> None:
        if not self.enabled:
            return
        if not (self.bot_token and self.chat_id):
            return
        if len(text) > _MAX_TELEGRAM_CHARS:
            text = text[: _MAX_TELEGRAM_CHARS - len(_TRUNCATION_MARKER)] + _TRUNCATION_MARKER
        bot = self._get_bot()
        await asyncio.wait_for(
            bot.send_message(chat_id=self.chat_id, text=text),
            timeout=self.send_timeout_s,
        )

    async def close(self) -> None:
        """Release the underlying HTTP transport. Safe to call multiple times."""
        if self._bot is None:
            return
        shutdown = getattr(self._bot, "shutdown", None)
        try:
            if shutdown is not None:
                result = shutdown()
                if asyncio.iscoroutine(result):
                    await result
        finally:
            self._bot = None


class NullTelegramClient:
    """Drop-in for observer bots and tests."""
    def __init__(self) -> None:
        self.sent: list[str] = []

    async def send(self, text: str) -> None:
        self.sent.append(text)

    async def close(self) -> None:
        return None
