"""Port: BotApi, the few Telegram Bot API calls ReCall needs. Adapters: TelegramBotApi (HTTPS), FakeBot in tests."""

from dataclasses import dataclass
from typing import Protocol


@dataclass
class Button:
    text: str
    url: str = ""        # opens a link
    callback: str = ""   # or comes back to the webhook as a callback_query


class ChatGone(Exception):
    """The user blocked the bot or deleted the chat: stop writing to it."""


class BotApi(Protocol):
    def send(self, chat_id: int, text: str, buttons: list[list[Button]] | None = None) -> None:
        """Send an HTML-formatted message (titles must be escaped by the caller)."""

    def answer_callback(self, callback_id: str, text: str) -> None: ...

    def set_webhook(self, url: str, secret: str) -> None: ...

    def username(self) -> str:
        """The bot's @username without the @, for t.me links."""
