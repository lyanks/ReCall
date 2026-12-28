"""The Telegram bot (idea №20): link an account with a one-time code, save forwarded links, send review reminders.

It lives inside the ReCall server: Telegram calls POST /api/telegram/webhook with every new message, so the free
Render instance wakes only when somebody writes to the bot. Works without AI (topics come from the same
automatic classifier as on the site).
"""

import hashlib
import hmac
import html
import logging
import re
import secrets
from datetime import datetime, timedelta, timezone

from pydantic import HttpUrl, TypeAdapter, ValidationError
from sqlalchemy import delete, or_, select, update
from sqlalchemy.orm import Session, sessionmaker

from ..library.links import link_key
from ..library.models import ALIVE, Item
from ..library.service import find_duplicate, new_link_item
from ..reminders.schedule import days_reached, due_items, mark_reviewed, review_day
from .models import TelegramCode, TelegramLink, TelegramUpdate
from .ports import BotApi, Button, ChatGone

log = logging.getLogger(__name__)

CODE_ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"  # no 0/O, 1/I: the code may be typed by hand
CODE_LENGTH = 8
CODE_TTL = timedelta(minutes=15)
MAX_LINKS = 10           # links saved from one message
MAX_IN_REMINDER = 8      # materials listed in one daily reminder; the rest wait for the next day
KEEP_UPDATES = timedelta(days=3)  # Telegram gives up retrying a delivery after 24 hours

_URL = TypeAdapter(HttpUrl)
URL_RE = re.compile(r"https?://[^\s<>\"'«»]+", re.IGNORECASE)
CODE_RE = re.compile(f"[{CODE_ALPHABET}]{{{CODE_LENGTH}}}")

T = {
    "hello": "Привіт! Я бот <b>ReCall</b>. Щоб зберігати посилання у свою бібліотеку, підключи акаунт: "
             "ReCall → Налаштування → Telegram → «Підключити».",
    "hello_linked": "Я на зв'язку. Пересилай мені посилання на відео, статті чи PDF, і я збережу їх у ReCall.",
    "help": "Пересилай або надсилай мені посилання (YouTube, TikTok, Instagram, статті, PDF), і я збережу їх "
            "у ReCall з автоматичною темою.\n\n"
            "Якщо в режимі підготовки ти позначиш матеріал «Повторити», я нагадаю про нього через 1, 3 і 7 днів.\n\n"
            "/reminders — увімкнути чи вимкнути нагадування\n/stop — відключити цей чат від ReCall",
    "linked": "Готово, акаунт ReCall підключено! Пересилай мені посилання, і вони з'являться в бібліотеці.\n\n"
              "Матеріали з позначкою «Повторити» я нагадуватиму через 1, 3 і 7 днів (вимкнути: /reminders).",
    "bad_code": "Цей код не підходить або вже минув. Отримай новий у ReCall → Налаштування → Telegram.",
    "not_linked": "Спершу підключи акаунт: ReCall → Налаштування → Telegram → «Підключити».",
    "unlinked": "Чат відключено від ReCall. Підключити знову можна в Налаштуваннях.",
    "reminders_on": "Нагадування про повторення увімкнено 🔔",
    "reminders_off": "Нагадування про повторення вимкнено 🔕",
    "no_link": "Не бачу посилання. Надішли або перешли повідомлення з посиланням.",
    "files": "Файли поки що додавай на сайті ReCall: перетягни файл на головну сторінку.",
    "open": "Відкрити в ReCall",
    "open_home": "Відкрити ReCall",
    "callback_done": "Записано: повторено ✅",
    "callback_gone": "Цей матеріал уже видалено.",
}


def _topic(name: str) -> str:
    return "«Без теми»" if name == "Unsorted" else f"тему «{html.escape(name)}»"


def _title(item: Item, limit: int = 90) -> str:
    title = item.title or item.url
    return html.escape(title if len(title) <= limit else title[: limit - 1] + "…")


def code_hash(code: str) -> str:
    return hashlib.sha256(code.encode()).hexdigest()


def normalize_code(text: str) -> str:
    return re.sub(r"[\s-]", "", text).upper()


def extract_urls(msg: dict) -> list[str]:
    """Links in a message or a forwarded post: plain links, links hidden behind words, "example.com" without https."""
    text = msg.get("text") or msg.get("caption") or ""
    entities = msg.get("entities") or msg.get("caption_entities") or []
    utf16 = text.encode("utf-16-le")  # Telegram counts offsets in UTF-16 code units
    found = []
    for e in entities:
        if e.get("type") == "text_link":
            found.append(e.get("url", ""))
        elif e.get("type") == "url":
            start, end = e.get("offset", 0) * 2, (e.get("offset", 0) + e.get("length", 0)) * 2
            s = utf16[start:end].decode("utf-16-le", "ignore")
            found.append(s if "://" in s else "https://" + s)
    found += [m.group(0).rstrip(".,;:!?)]}") for m in URL_RE.finditer(text)]
    urls, seen = [], set()
    for raw in found:
        try:
            url = str(_URL.validate_python(raw.strip()))
        except ValidationError:
            continue
        if link_key(url) not in seen:
            seen.add(link_key(url))
            urls.append(url)
    return urls[:MAX_LINKS]


class TelegramBot:
    def __init__(self, api: BotApi | None, token: str, session_factory: sessionmaker, ingestion, tasks,
                 public_url: str = ""):
        self.api = api
        self.enabled = api is not None and bool(token)
        # Telegram sends this back in X-Telegram-Bot-Api-Secret-Token with every webhook call. Derived from the
        # token, so there is no second secret to set up; anyone without the token cannot fake an update.
        self.webhook_secret = hmac.new(token.encode(), b"recall-telegram-webhook", hashlib.sha256).hexdigest() if token else ""
        self.session_factory = session_factory
        self.ingestion = ingestion
        self.tasks = tasks
        self.public_url = public_url.rstrip("/")

    # ---------- set-up ----------

    def register_webhook(self) -> None:
        """Point Telegram at this server (runs at start-up; safe to repeat)."""
        if not self.enabled or not self.public_url.startswith("https://"):
            return
        try:
            self.api.set_webhook(f"{self.public_url}/api/telegram/webhook", self.webhook_secret)
            log.info("telegram webhook set to %s/api/telegram/webhook", self.public_url)
        except Exception:
            log.exception("could not set the telegram webhook")

    def username(self) -> str:
        try:
            return self.api.username() if self.enabled else ""
        except Exception:
            log.exception("telegram getMe failed")
            return ""

    # ---------- the account side (Settings) ----------

    def new_code(self, db: Session, user_id: int) -> str:
        """A fresh one-time code for the user; older unused codes stop working."""
        self.purge(db)
        db.execute(delete(TelegramCode).where(TelegramCode.user_id == user_id, TelegramCode.used_at.is_(None)))
        code = "".join(secrets.choice(CODE_ALPHABET) for _ in range(CODE_LENGTH))
        db.add(TelegramCode(code_hash=code_hash(code), user_id=user_id, expires_at=datetime.now(timezone.utc) + CODE_TTL))
        db.commit()
        return code

    def purge(self, db: Session) -> None:
        now = datetime.now(timezone.utc)
        db.execute(delete(TelegramUpdate).where(TelegramUpdate.received_at < now - KEEP_UPDATES))
        db.execute(delete(TelegramCode).where(TelegramCode.expires_at < now - timedelta(days=1)))

    # ---------- webhook ----------

    def seen_before(self, db: Session, update_id: int) -> bool:
        """Record the update; True if it was already handled (a retried delivery)."""
        if db.get(TelegramUpdate, update_id) is not None:
            return True
        db.add(TelegramUpdate(update_id=update_id))
        try:
            db.commit()
        except Exception:  # the same update arriving twice at the same moment: the primary key stops the second
            db.rollback()
            return True
        return False

    def handle(self, db: Session, update: dict) -> None:
        if cq := update.get("callback_query"):
            return self._callback(db, cq)
        msg = update.get("message")
        if not msg or (msg.get("chat") or {}).get("type") != "private":
            return  # groups and channels are not supported
        chat_id = msg["chat"]["id"]
        text = (msg.get("text") or msg.get("caption") or "").strip()
        link = db.scalar(select(TelegramLink).where(TelegramLink.chat_id == chat_id))

        cmd, _, arg = text.partition(" ")
        cmd = cmd.split("@")[0].lower() if text.startswith("/") else ""
        if cmd == "/start":
            if arg.strip():
                return self._link(db, chat_id, arg)
            return self._say(chat_id, T["hello_linked" if link else "hello"])
        if cmd == "/help":
            return self._say(chat_id, T["help"])
        if cmd in ("/stop", "/unlink"):
            if link:
                db.delete(link)
                db.commit()
            return self._say(chat_id, T["unlinked"] if link else T["not_linked"])
        if cmd == "/reminders":
            if not link:
                return self._say(chat_id, T["not_linked"])
            link.reminders = not link.reminders
            db.commit()
            return self._say(chat_id, T["reminders_on" if link.reminders else "reminders_off"])
        if link is None:
            if CODE_RE.fullmatch(normalize_code(text)):  # the code typed in without /start
                return self._link(db, chat_id, text)
            return self._say(chat_id, T["not_linked"])

        urls = extract_urls(msg)
        if not urls:
            has_file = any(k in msg for k in ("document", "photo", "video", "audio"))
            return self._say(chat_id, T["files" if has_file else "no_link"])
        for url in urls:
            self._save(db, link.user_id, chat_id, url)

    def _link(self, db: Session, chat_id: int, code: str) -> None:
        now = datetime.now(timezone.utc)
        h = code_hash(normalize_code(code))
        # one UPDATE, so a code works exactly once even if two messages race
        used = db.execute(update(TelegramCode).where(TelegramCode.code_hash == h, TelegramCode.used_at.is_(None),
                                                     TelegramCode.expires_at > now).values(used_at=now)).rowcount
        if not used:
            db.rollback()
            return self._say(chat_id, T["bad_code"])
        user_id = db.get(TelegramCode, h).user_id
        # one chat per account and one account per chat: the new link replaces older ones
        db.execute(delete(TelegramLink).where(or_(TelegramLink.chat_id == chat_id, TelegramLink.user_id == user_id)))
        db.add(TelegramLink(user_id=user_id, chat_id=chat_id))
        db.commit()
        self._say(chat_id, T["linked"])

    def _save(self, db: Session, user_id: int, chat_id: int, url: str) -> None:
        if dup := find_duplicate(db, user_id, url):
            return self._say(chat_id, f"Це вже є в бібліотеці, {_topic(dup.topic)}:\n<b>{_title(dup)}</b>",
                             self._open(dup))
        item = new_link_item(db, user_id, url, self.ingestion)
        db.commit()
        self.tasks.enqueue(self.after_saved, item.id, chat_id)

    def after_saved(self, item_id: int, chat_id: int) -> None:
        """Background job: read the link like the site does, then tell the user which topic it went to."""
        self.ingestion.process(item_id, False)
        db = self.session_factory()
        try:
            item = db.get(Item, item_id)
            if item is None or item.deleted_at is not None:
                return
            if item.status == "failed":
                text = (f"Збережено в {_topic(item.topic)}, але сторінку не вдалося прочитати. "
                        "На сайті можна натиснути «Спробувати ще раз» або додати ключові слова.")
            else:
                text = f"✅ Збережено в {_topic(item.topic)}\n<b>{_title(item)}</b>"
            self._say(chat_id, text, self._open(item))
        finally:
            db.close()

    def _callback(self, db: Session, cq: dict) -> None:
        action, _, raw_id = (cq.get("data") or "").partition(":")
        chat_id = ((cq.get("message") or {}).get("chat") or {}).get("id") or (cq.get("from") or {}).get("id")
        link = db.scalar(select(TelegramLink).where(TelegramLink.chat_id == chat_id))
        item = db.get(Item, int(raw_id)) if raw_id.isdigit() else None
        if link is None or item is None or item.owner_id != link.user_id or item.deleted_at is not None:
            return self._answer(cq, T["callback_gone"] if link else T["not_linked"])
        if action == "done":
            mark_reviewed(item)
            answer = T["callback_done"]
        else:
            return self._answer(cq, "")
        db.commit()
        self._answer(cq, answer)

    # ---------- reminders (idea №19) ----------

    def send_reminders(self, db: Session, now: datetime | None = None) -> dict:
        """One message per linked user with the materials whose review day (1, 3, 7) came today.
        A material is reminded about once per review day, so calling this twice sends nothing new."""
        if not self.enabled:
            return {"telegram": False, "users": 0, "items": 0}
        now = now or datetime.now(timezone.utc)
        self.purge(db)
        db.commit()
        users = items_sent = 0
        for link in db.scalars(select(TelegramLink).where(TelegramLink.reminders.is_(True))).all():
            todo = [i for i in due_items(db, link.user_id, now) if days_reached(i, now) > (i.review_sent or 0)]
            if not todo:
                continue
            shown = todo[:MAX_IN_REMINDER]
            lines = [f"🔁 <b>Час повторити</b> ({len(todo)}):", ""]
            for n, item in enumerate(shown, 1):
                title = f'<a href="{self._item_url(item)}">{_title(item, 70)}</a>' if self.public_url else _title(item, 70)
                lines.append(f"{n}. {title} · {html.escape(item.topic if item.topic != 'Unsorted' else 'Без теми')}"
                             f" · день {review_day(item, now)}")
            if len(todo) > len(shown):
                lines.append(f"…і ще {len(todo) - len(shown)} — завтра або на сайті.")
            lines += ["", "Коли повториш, натисни ✅ з номером матеріалу."]
            done = [Button(f"✅ {n}", callback=f"done:{i.id}") for n, i in enumerate(shown, 1)]
            buttons = [done[k:k + 4] for k in range(0, len(done), 4)]
            if self.public_url.startswith("https://"):
                buttons.append([Button(T["open_home"], url=f"{self.public_url}/#/")])
            try:
                self.api.send(link.chat_id, "\n".join(lines), buttons)
            except ChatGone:  # blocked the bot: forget the chat
                db.delete(link)
                db.commit()
                continue
            except Exception:
                log.exception("reminder to user %s failed", link.user_id)
                continue
            for item in shown:
                item.review_sent = days_reached(item, now)
            db.commit()
            users += 1
            items_sent += len(shown)
        return {"telegram": True, "users": users, "items": items_sent}

    # ---------- helpers ----------

    def _item_url(self, item: Item) -> str:
        return f"{self.public_url}/#/item/{item.id}"

    def _open(self, item: Item) -> list[list[Button]] | None:
        # Telegram accepts only public https links on buttons
        return [[Button(T["open"], url=self._item_url(item))]] if self.public_url.startswith("https://") else None

    def _say(self, chat_id: int, text: str, buttons=None) -> None:
        try:
            self.api.send(chat_id, text, buttons)
        except ChatGone:
            pass
        except Exception:
            log.exception("telegram send failed")

    def _answer(self, cq: dict, text: str) -> None:
        try:
            self.api.answer_callback(cq.get("id", ""), text)
        except Exception:
            log.exception("telegram answerCallbackQuery failed")
