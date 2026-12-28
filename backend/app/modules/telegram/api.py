import hmac
import logging

from fastapi import APIRouter, Body, Depends, Header, HTTPException, Request, status
from pydantic import BaseModel
from sqlalchemy import delete
from sqlalchemy.orm import Session

from ...db import get_db
from ..identity.api import current_user
from ..identity.models import User
from .models import TelegramLink
from .service import CODE_TTL, TelegramBot

router = APIRouter(prefix="/telegram", tags=["telegram"])


def _bot(request: Request) -> TelegramBot:
    return request.app.state.telegram


class TelegramStatus(BaseModel):
    enabled: bool          # the server has a bot token
    linked: bool = False
    reminders: bool = True
    bot: str = ""          # @username without the @


@router.get("", response_model=TelegramStatus)
def status_(request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    bot = _bot(request)
    if not bot.enabled:
        return TelegramStatus(enabled=False)
    link = db.get(TelegramLink, user.id)
    return TelegramStatus(enabled=True, linked=link is not None, reminders=link.reminders if link else True,
                          bot=bot.username())


class LinkCode(BaseModel):
    code: str
    link: str          # t.me deep link that sends /start <code> in one tap ("" if the bot name is unknown)
    expires_in: int    # seconds


@router.post("/code", response_model=LinkCode)
def new_code(request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """A one-time code to link a Telegram chat: valid for 15 minutes, works once."""
    bot = _bot(request)
    if not bot.enabled:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, {"code": "telegram_off", "message": "Telegram bot is not set up"})
    code = bot.new_code(db, user.id)
    name = bot.username()
    return LinkCode(code=code, link=f"https://t.me/{name}?start={code}" if name else "",
                    expires_in=int(CODE_TTL.total_seconds()))


class TelegramSettings(BaseModel):
    reminders: bool


@router.patch("", response_model=TelegramStatus)
def update_settings(body: TelegramSettings, request: Request, user: User = Depends(current_user),
                    db: Session = Depends(get_db)):
    link = db.get(TelegramLink, user.id)
    if link is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Telegram is not linked")
    link.reminders = body.reminders
    db.commit()
    return TelegramStatus(enabled=True, linked=True, reminders=link.reminders, bot=_bot(request).username())


@router.delete("", status_code=status.HTTP_204_NO_CONTENT)
def unlink(user: User = Depends(current_user), db: Session = Depends(get_db)):
    db.execute(delete(TelegramLink).where(TelegramLink.user_id == user.id))
    db.commit()


@router.post("/webhook", include_in_schema=False)
def webhook(request: Request, update: dict = Body(...), db: Session = Depends(get_db),
            x_telegram_bot_api_secret_token: str = Header("")):
    """Telegram calls this with every message to the bot. Only calls carrying our secret are accepted."""
    bot = _bot(request)
    if not bot.enabled:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    if not hmac.compare_digest(x_telegram_bot_api_secret_token.encode(), bot.webhook_secret.encode()):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Wrong secret")
    update_id = update.get("update_id")
    if not isinstance(update_id, int) or bot.seen_before(db, update_id):
        return {"ok": True}  # a retried delivery: already handled
    try:
        bot.handle(db, update)
    except Exception:  # answer 200 anyway: a retry would hit the same bug
        db.rollback()
        logging.getLogger(__name__).exception("telegram update %s failed", update_id)
    return {"ok": True}
