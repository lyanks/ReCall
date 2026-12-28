"""Saving a link, shared by the site (POST /items) and the Telegram bot."""

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..analytics.service import log_event
from .links import link_key
from .models import ALIVE, Item


def find_duplicate(db: Session, owner_id: int, url: str) -> Item | None:
    """The user's material with the same link (see link_key), newest first. Uploads never count."""
    key = link_key(url)
    rows = db.execute(select(Item.id, Item.url).where(Item.owner_id == owner_id, ALIVE)
                      .order_by(Item.created_at.desc(), Item.id.desc())).all()
    found = next((item_id for item_id, u in rows if link_key(u) == key), None)
    return db.get(Item, found) if found else None


def new_link_item(db: Session, owner_id: int, url: str, ingestion, topic: str = "") -> Item:
    """Add the link to the session as a "processing" item (the caller commits and queues ingestion.process)."""
    item = Item(owner_id=owner_id, url=url, source_type=ingestion.detect_type(url), title=url, topic=topic or "Unsorted")
    db.add(item)
    log_event(db, owner_id, "add_item")
    db.flush()  # gives item.id
    return item
