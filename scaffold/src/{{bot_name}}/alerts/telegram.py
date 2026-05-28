"""Telegram client wrapper. Stateless; the AlertQueue calls into this."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
from typing import Protocol


class TelegramSender(Protocol):
    async def send(self, text: str) -> None: ...


@dataclass
class TelegramClient:
    bot_token: str
    chat_id: str
    enabled: bool = True

    async def send(self, text: str) -> None:
        if not self.enabled:
            return
        if not (self.bot_token and self.chat_id):
            return
        # Lazy import so tests + observer bots don't pay the import cost
        from telegram import Bot

        bot = Bot(token=self.bot_token)
        async with bot:
            await bot.send_message(chat_id=self.chat_id, text=text)


class NullTelegramClient:
    """Drop-in for observer bots and tests."""
    def __init__(self) -> None:
        self.sent: list[str] = []

    async def send(self, text: str) -> None:
        self.sent.append(text)
