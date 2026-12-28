import hmac

from fastapi import APIRouter, Depends, Header, HTTPException, Request, status
from pydantic import BaseModel
from sqlalchemy.orm import Session

from ... import config
from ...db import get_db
from ..identity.api import current_user
from ..identity.models import User
from ..library.api import ItemOut, _own, to_out
from .schedule import due_items, mark_reviewed, review_day

router = APIRouter(prefix="/reviews", tags=["reminders"])


class DueItem(ItemOut):
    review_day: int  # 1, 3 or 7: which review this is


@router.get("/due", response_model=list[DueItem])
def list_due(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Materials marked "review" whose 1st, 3rd or 7th day has come and that the user has not gone over yet
    ("Повторити сьогодні" on Home). Works for everyone, with or without the Telegram bot."""
    return [DueItem(**to_out(i).model_dump(), review_day=review_day(i)) for i in due_items(db, user.id)[:30]]


@router.post("/{item_id}/done", response_model=ItemOut)
def reviewed(item_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The user went over the material today: it comes back at its next review day (or not at all after day 7).
    The "review" mark itself stays until the user marks it "learned"."""
    item = _own(item_id, user, db)
    mark_reviewed(item)
    db.commit()
    return to_out(item)


cron_router = APIRouter(tags=["reminders"])


@cron_router.post("/reminders/run", include_in_schema=False)
def run_reminders(request: Request, x_cron_secret: str = Header(""), db: Session = Depends(get_db)):
    """Called once a day by GitHub Actions (.github/workflows/reminders.yml): sends the Telegram reminders.
    Safe to call again: a reminder goes out once per material and review day."""
    if not config.REMINDERS_SECRET:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Not found")
    if not hmac.compare_digest(x_cron_secret.encode(), config.REMINDERS_SECRET.encode()):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Wrong secret")
    return request.app.state.telegram.send_reminders(db)
