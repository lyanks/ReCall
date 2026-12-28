import logging

import httpx

from .ports import Button, ChatGone

log = logging.getLogger(__name__)


class TelegramBotApi:
    """Telegram Bot API over HTTPS. The token is only ever read from the environment."""

    def __init__(self, token: str, timeout: float = 15):
        self._base = f"https://api.telegram.org/bot{token}/"
        self._timeout = timeout
        self._username = ""

    def _call(self, method: str, **params) -> dict:
        try:
            r = httpx.post(self._base + method, json=params, timeout=self._timeout)
        except httpx.HTTPError as e:  # from None: the exception may carry the URL, and the URL carries the token
            raise RuntimeError(f"Telegram {method} failed: {type(e).__name__}") from None
        data = r.json() if r.headers.get("content-type", "").startswith("application/json") else {}
        if r.status_code == 403 or (r.status_code == 400 and "chat not found" in data.get("description", "")):
            raise ChatGone(data.get("description", ""))
        if not data.get("ok"):
            # never log the URL: it contains the token
            raise RuntimeError(f"Telegram {method} failed: {r.status_code} {data.get('description', '')}")
        return data.get("result") or {}

    def send(self, chat_id, text, buttons=None):
        params = {"chat_id": chat_id, "text": text, "parse_mode": "HTML", "link_preview_options": {"is_disabled": True}}
        if buttons:
            params["reply_markup"] = {"inline_keyboard": [[_button(b) for b in row] for row in buttons]}
        self._call("sendMessage", **params)

    def answer_callback(self, callback_id, text):
        self._call("answerCallbackQuery", callback_query_id=callback_id, text=text)

    def set_webhook(self, url, secret):
        self._call("setWebhook", url=url, secret_token=secret, allowed_updates=["message", "callback_query"],
                   drop_pending_updates=False)

    def username(self):
        if not self._username:
            self._username = self._call("getMe").get("username", "")
        return self._username


def _button(b: Button) -> dict:
    return {"text": b.text, "url": b.url} if b.url else {"text": b.text, "callback_data": b.callback}
