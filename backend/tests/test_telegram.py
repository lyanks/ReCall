from datetime import datetime, timedelta, timezone

import pytest
from fastapi.testclient import TestClient

from app.db import SessionLocal
from app.main import app
from app.modules.library.models import Item
from app.modules.telegram.models import TelegramCode, TelegramLink
from app.modules.telegram.ports import ChatGone
from app.modules.telegram.service import TelegramBot, code_hash, extract_urls

from test_api import h
from test_api import fake_extractors  # noqa: F401

client = TestClient(app)


class FakeBot:
    def __init__(self):
        self.sent, self.answers, self.blocked = [], [], set()

    def send(self, chat_id, text, buttons=None):
        if chat_id in self.blocked:
            raise ChatGone("blocked")
        self.sent.append((chat_id, text, buttons))

    def answer_callback(self, callback_id, text):
        self.answers.append(text)

    def set_webhook(self, url, secret):
        self.webhook = (url, secret)

    def username(self):
        return "recall_test_bot"

    def last(self, chat_id):
        return next(text for c, text, _ in reversed(self.sent) if c == chat_id)


@pytest.fixture
def bot(monkeypatch):
    fake = FakeBot()
    tg = TelegramBot(fake, "123:token", SessionLocal, app.state.ingestion, app.state.tasks, "https://recall.example")
    monkeypatch.setattr(app.state, "telegram", tg)
    fake.tg = tg
    return fake


_next_update = iter(range(1000, 100000))


def send(bot, chat_id, text="", update_id=None, secret=None, **extra):
    update = {"update_id": update_id or next(_next_update),
              "message": {"chat": {"id": chat_id, "type": "private"}, "text": text, **extra}}
    return client.post("/api/telegram/webhook", json=update,
                       headers={"X-Telegram-Bot-Api-Secret-Token": bot.tg.webhook_secret if secret is None else secret})


def link(bot, u, chat_id):
    code = client.post("/api/telegram/code", headers=u).json()["code"]
    send(bot, chat_id, f"/start {code}")
    return code


def test_bot_off_without_token():
    assert client.get("/api/telegram", headers=h()).json() == {"enabled": False, "linked": False, "reminders": True, "bot": ""}
    assert client.post("/api/telegram/code", headers=h()).status_code == 503
    assert client.post("/api/telegram/webhook", json={"update_id": 1}).status_code == 404


def test_webhook_checks_telegram_secret(bot):
    assert send(bot, 1, "/start", secret="").status_code == 403
    assert send(bot, 1, "/start", secret="guess").status_code == 403
    assert bot.sent == []
    assert send(bot, 1, "/start").status_code == 200 and "підключи акаунт" in bot.last(1)


def test_link_with_one_time_code(bot):
    u = h("tg-link@ucu.edu.ua")
    r = client.post("/api/telegram/code", headers=u).json()
    assert r["link"] == f"https://t.me/recall_test_bot?start={r['code']}" and r["expires_in"] == 900
    send(bot, 501, f"/start {r['code']}")
    assert "підключено" in bot.last(501)
    assert client.get("/api/telegram", headers=u).json()["linked"] is True
    send(bot, 502, f"/start {r['code']}")  # a second chat with the same code
    assert "не підходить" in bot.last(502)
    with SessionLocal() as db:
        assert db.query(TelegramLink).filter_by(chat_id=502).count() == 0
        assert db.get(TelegramCode, r["code"]) is None  # only the hash is stored


def test_code_typed_by_hand_and_expired_code(bot):
    u = h("tg-typed@ucu.edu.ua")
    code = client.post("/api/telegram/code", headers=u).json()["code"]
    with SessionLocal() as db:  # let it expire
        db.get(TelegramCode, code_hash(code)).expires_at = datetime.now(timezone.utc) - timedelta(minutes=1)
        db.commit()
    send(bot, 601, code)
    assert "не підходить" in bot.last(601)
    old = client.post("/api/telegram/code", headers=u).json()["code"]
    code = client.post("/api/telegram/code", headers=u).json()["code"]
    send(bot, 601, old)  # a newer code makes the older one useless
    assert "не підходить" in bot.last(601)
    send(bot, 601, f"{code[:4].lower()} {code[4:].lower()}")  # spaces and lower case are fine
    assert "підключено" in bot.last(601)


def test_forwarded_link_is_saved_once_even_if_telegram_retries(bot):
    u = h("tg-save@ucu.edu.ua")
    link(bot, u, 701)
    text = "Подивись 👀 example.com/bigo і ще"
    entities = [{"type": "url", "offset": 12, "length": 16}]  # offsets count UTF-16 units (👀 is two)
    send(bot, 701, text, update_id=777, entities=entities)
    send(bot, 701, text, update_id=777, entities=entities)  # the same delivery again
    items = client.get("/api/items", headers=u).json()
    assert [i["url"] for i in items] == ["https://example.com/bigo"]
    assert items[0]["status"] == "ready" and items[0]["topic"] == "Algorithms"
    saved = [(t, b) for c, t, b in bot.sent if c == 701 and "Збережено" in t]
    assert len(saved) == 1 and "тему «Algorithms»" in saved[0][0] and "Big-O explained" in saved[0][0]
    assert saved[0][1][0][0].url == f"https://recall.example/#/item/{items[0]['id']}"
    # a new message with the same link: "already in the library", nothing new saved
    send(bot, 701, "https://example.com/bigo")
    assert "вже є" in bot.last(701) and len(client.get("/api/items", headers=u).json()) == 1


def test_messages_without_links_and_unlinked_chats(bot):
    send(bot, 801, "https://example.com/x")
    assert "Спершу підключи" in bot.last(801)
    link(bot, h("tg-nolink@ucu.edu.ua"), 801)
    send(bot, 801, "просто текст")
    assert "Не бачу посилання" in bot.last(801)
    send(bot, 801, "", document={"file_id": "x"})
    assert "Файли" in bot.last(801)
    client.post("/api/telegram/webhook", json={"update_id": 99999, "message": {"chat": {"id": -5, "type": "group"}, "text": "hi"}},
                headers={"X-Telegram-Bot-Api-Secret-Token": bot.tg.webhook_secret})
    assert all(c != -5 for c, _, _ in bot.sent)  # groups are ignored


def test_extract_urls():
    msg = {"text": "Лекція тут", "entities": [{"type": "text_link", "offset": 0, "length": 6, "url": "https://ucu.edu.ua/l1"}]}
    assert extract_urls(msg) == ["https://ucu.edu.ua/l1"]
    assert extract_urls({"caption": "див. https://a.com/x, і https://a.com/x."}) == ["https://a.com/x"]
    assert extract_urls({"text": "javascript:alert(1) ftp://x.org"}) == []


def test_unlink_and_reminder_toggle(bot):
    u = h("tg-unlink@ucu.edu.ua")
    link(bot, u, 901)
    assert client.patch("/api/telegram", json={"reminders": False}, headers=u).json()["reminders"] is False
    send(bot, 901, "/reminders")
    assert "увімкнено" in bot.last(901)
    assert client.delete("/api/telegram", headers=u).status_code == 204
    assert client.get("/api/telegram", headers=u).json()["linked"] is False
    send(bot, 901, "https://example.com/a")
    assert "Спершу підключи" in bot.last(901)


def _review_item(u, url, days_ago):
    item_id = client.post("/api/items", json={"url": url}, headers=u).json()["id"]
    client.patch(f"/api/items/{item_id}", json={"study": "review"}, headers=u)
    with SessionLocal() as db:
        db.get(Item, item_id).studied_at = datetime.now(timezone.utc) - timedelta(days=days_ago)
        db.commit()
    return item_id


def test_daily_reminders(bot):
    u, quiet = h("tg-rem@ucu.edu.ua"), h("tg-quiet@ucu.edu.ua")
    link(bot, u, 1001)
    link(bot, quiet, 1002)
    client.patch("/api/telegram", json={"reminders": False}, headers=quiet)
    due = _review_item(u, "https://example.com/rem1", 1)
    _review_item(u, "https://example.com/rem2", 0)  # marked today: not yet
    _review_item(quiet, "https://example.com/rem3", 3)
    bot.sent.clear()

    with SessionLocal() as db:
        assert bot.tg.send_reminders(db) == {"telegram": True, "users": 1, "items": 1}
    [(chat, text, buttons)] = bot.sent
    assert chat == 1001 and "Час повторити</b> (1)" in text and "день 1" in text
    assert buttons[0][0].callback == f"done:{due}"
    with SessionLocal() as db:  # a second run the same day sends nothing new
        assert bot.tg.send_reminders(db)["users"] == 0

    # ✅ in the message: reviewed, gone from "today" on the site too
    client.post("/api/telegram/webhook", json={"update_id": 55555, "callback_query": {
        "id": "cb", "data": f"done:{due}", "message": {"chat": {"id": 1001}}}},
        headers={"X-Telegram-Bot-Api-Secret-Token": bot.tg.webhook_secret})
    assert bot.answers == ["Записано: повторено ✅"]
    assert client.get("/api/reviews/due", headers=u).json() == []
    # another chat cannot press buttons for this material
    client.post("/api/telegram/webhook", json={"update_id": 55556, "callback_query": {
        "id": "cb2", "data": f"done:{due}", "message": {"chat": {"id": 1002}}}},
        headers={"X-Telegram-Bot-Api-Secret-Token": bot.tg.webhook_secret})
    assert bot.answers[-1] == "Цей матеріал уже видалено."

    # day 3 comes; the user blocked the bot meanwhile: the chat is forgotten
    with SessionLocal() as db:
        db.get(Item, due).studied_at = datetime.now(timezone.utc) - timedelta(days=3)
        db.commit()
    bot.blocked.add(1001)
    with SessionLocal() as db:
        assert bot.tg.send_reminders(db)["users"] == 0
    assert client.get("/api/telegram", headers=u).json()["linked"] is False
    assert [i["review_day"] for i in client.get("/api/reviews/due", headers=u).json()] == [3]  # the site still shows it


def test_webhook_registered_at_public_url(bot):
    bot.tg.register_webhook()
    assert bot.webhook == ("https://recall.example/api/telegram/webhook", bot.tg.webhook_secret)
