from datetime import datetime, timedelta, timezone

from sqlalchemy import (JSON, Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, delete, select,
                        update)
from sqlalchemy import false as sa_false
from sqlalchemy.orm import Mapped, mapped_column

from ...db import Base


class Item(Base):
    """One saved study material: a web page, a YouTube video or a PDF."""

    __tablename__ = "items"

    id: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    source_type: Mapped[str] = mapped_column(String(20))  # web | youtube | tiktok | instagram | pdf | doc | image
    url: Mapped[str] = mapped_column(Text)
    title: Mapped[str] = mapped_column(Text, default="")
    # the user renamed it: fetching the source again keeps their title
    custom_title: Mapped[bool] = mapped_column(Boolean, default=False, server_default=sa_false())
    image_url: Mapped[str] = mapped_column(Text, default="", server_default="")  # preview picture
    topic: Mapped[str] = mapped_column(String(120), default="Unsorted")
    text: Mapped[str] = mapped_column(Text, default="")
    # AI digest (empty when no LLM is configured or it has not run yet)
    summary: Mapped[str] = mapped_column(Text, default="", server_default="")
    summary_en: Mapped[str] = mapped_column(Text, default="", server_default="")
    key_topics: Mapped[list] = mapped_column(JSON, default=list, server_default="[]")
    key_topics_en: Mapped[list] = mapped_column(JSON, default=list, server_default="[]")
    keywords: Mapped[str] = mapped_column(Text, default="", server_default="")
    # the last AI digest failed at this time (API down, a refusal); start-up backfill waits a day before trying again
    digest_failed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    # the user's own key phrases (e.g. for a TikTok whose content we could not read)
    tags: Mapped[list] = mapped_column(JSON, default=list, server_default="[]")
    # the user's own free-text note ("важливе на 12-й хвилині", "було на екзамені"); searchable like tags
    note: Mapped[str] = mapped_column(Text, default="", server_default="")
    # Exam prep marks ("" | "review" | "learned") and the 1-3-7 day review reminders were removed in v0.11.1:
    # ReCall is about saving and finding, not studying. The columns stay, with their data, so that can be undone.
    study: Mapped[str] = mapped_column(String(12), default="", server_default="")
    studied_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    review_done: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    review_sent: Mapped[int] = mapped_column(Integer, default=0, server_default="0")
    status: Mapped[str] = mapped_column(String(20), default="processing")  # processing | ready | failed
    # when the current background job was queued; lets start-up find jobs a restart lost (see IngestionService.recover)
    processing_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True,
                                                              default=lambda: datetime.now(timezone.utc))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
    # deleted, but kept for UNDO_WINDOW so "Undo" can bring it back; hidden everywhere meanwhile (see purge_deleted)
    deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True, index=True)


# Every query for what the user sees filters with this: a deleted item waiting for "Undo" is gone for them.
ALIVE = Item.deleted_at.is_(None)
# How long a deleted item (and its file) can still be restored. The UI offers "Undo" for a few seconds;
# the server waits longer, so a slow phone or a lost reply never loses the undo.
UNDO_WINDOW = timedelta(minutes=10)


def purge_deleted(db) -> int:
    """Remove for good the items deleted more than UNDO_WINDOW ago, with their uploaded files. Returns how many."""
    from ..files.models import StoredFile  # files depend on library, not the other way round

    cutoff = datetime.now(timezone.utc) - UNDO_WINDOW
    ids = db.scalars(select(Item.id).where(Item.deleted_at.is_not(None), Item.deleted_at < cutoff)).all()
    if ids:
        db.execute(delete(StoredFile).where(StoredFile.item_id.in_(ids)))
        db.execute(delete(Item).where(Item.id.in_(ids)))
    return len(ids)


# A job takes seconds (the slowest path, the AI with its retries, stays under ~4 min). An item still
# "processing" after this lost its job (a restart, a crash) and shows as failed instead of spinning forever.
STUCK_AFTER = timedelta(minutes=10)


def expire_stuck(db, owner_id: int | None = None) -> int:
    """Mark items whose job has run longer than STUCK_AFTER as failed. Returns how many."""
    cutoff = datetime.now(timezone.utc) - STUCK_AFTER
    stmt = (update(Item).where(Item.status == "processing", Item.processing_since < cutoff, ALIVE)
            .values(status="failed", processing_since=None))
    if owner_id is not None:
        stmt = stmt.where(Item.owner_id == owner_id)
    return db.execute(stmt).rowcount or 0


def mark_processing(item: "Item") -> None:
    """Queue the item for (another) background pass."""
    item.status = "processing"
    item.processing_since = datetime.now(timezone.utc)


SOCIAL = {"tiktok", "instagram"}
# uploaded files live at /api/files/<token>/<name>; the link works without a login header
FILE_URL_PREFIX = "/api/files/"


def is_upload(item: "Item") -> bool:
    return (item.url or "").startswith(FILE_URL_PREFIX)
# words our social extractors add themselves; they say nothing about the content
_FILLER = {"tiktok", "instagram", "reel", "допис", "відео", "від", "post", "video"}


def content_unknown(item: "Item") -> bool:
    """A TikTok/Instagram post that gave us little more than its author's name.

    Nothing to summarise, so we skip the AI call (saves tokens) and ask the user for key phrases instead.
    """
    if item.source_type not in SOCIAL:
        return False
    words = [w for w in (item.text or "").lower().replace("#", " ").split() if w not in _FILLER and len(w) > 2]
    return len(words) < 4


class TopicShare(Base):
    """A view-only link to one of the user's topics (idea №23). Off until the owner creates it; deleting the row
    switches the link off for good (a new link gets a new token). Personal notes are never shown through it."""

    __tablename__ = "topic_shares"
    __table_args__ = (UniqueConstraint("owner_id", "topic"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    owner_id: Mapped[int] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    topic: Mapped[str] = mapped_column(String(120))
    token: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))
