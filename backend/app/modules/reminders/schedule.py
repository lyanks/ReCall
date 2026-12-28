"""Review reminders (idea №19): a material marked "review" comes back 1, 3 and 7 days after the mark.

No AI and no extra tables: the item keeps studied_at (when it was marked), review_done (how many of the three
days the user has already gone over it) and review_sent (how many a Telegram reminder went out for).
Days are calendar days in REMINDER_TZ, so a mark made at 23:00 is due the next morning.
"""

from datetime import date, datetime, timezone
from zoneinfo import ZoneInfo

from sqlalchemy import select
from sqlalchemy.orm import Session

from ... import config
from ..library.models import ALIVE, Item

REVIEW_DAYS = (1, 3, 7)


def _local_day(moment: datetime) -> date:
    if moment.tzinfo is None:  # SQLite gives naive datetimes back; they are UTC
        moment = moment.replace(tzinfo=timezone.utc)
    return moment.astimezone(ZoneInfo(config.REMINDER_TZ)).date()


def days_reached(item: Item, now: datetime | None = None) -> int:
    """How many of the review days (1, 3, 7) have come for this item: 0..3."""
    if item.study != "review" or item.studied_at is None:
        return 0
    passed = (_local_day(now or datetime.now(timezone.utc)) - _local_day(item.studied_at)).days
    return sum(passed >= d for d in REVIEW_DAYS)


def is_due(item: Item, now: datetime | None = None) -> bool:
    """A review day has come that the user has not gone over yet."""
    return days_reached(item, now) > (item.review_done or 0)


def review_day(item: Item, now: datetime | None = None) -> int:
    """The latest review day that has come (1, 3 or 7), for "day 3 of 7" in the UI."""
    reached = days_reached(item, now)
    return REVIEW_DAYS[reached - 1] if reached else 0


def due_items(db: Session, owner_id: int, now: datetime | None = None) -> list[Item]:
    """The user's materials to go over today, the longest waiting first."""
    rows = db.scalars(select(Item).where(Item.owner_id == owner_id, ALIVE, Item.study == "review")
                      .order_by(Item.studied_at, Item.id)).all()
    return [i for i in rows if is_due(i, now)]


def mark_reviewed(item: Item, now: datetime | None = None) -> None:
    """The user went over it: every review day that has come so far counts as done."""
    reached = days_reached(item, now)
    item.review_done = max(item.review_done or 0, reached)
    item.review_sent = max(item.review_sent or 0, reached)
