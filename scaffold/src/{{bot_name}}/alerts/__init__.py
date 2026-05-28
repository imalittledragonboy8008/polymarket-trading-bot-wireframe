"""Alert dispatch (Telegram + background queue) + stable event constants."""
from {{bot_name}}.alerts.events import EVENT
from {{bot_name}}.alerts.queue import AlertQueue
from {{bot_name}}.alerts.telegram import TelegramClient

__all__ = ["EVENT", "AlertQueue", "TelegramClient"]
