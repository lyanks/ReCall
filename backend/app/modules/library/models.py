from datetime import datetime, timedelta, timezone

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, String, Text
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
    # the user's own key phrases (e.g. for a TikTok whose content we could not read)
    tags: Mapped[list] = mapped_column(JSON, default=list, server_default="[]")
    status: Mapped[str] = mapped_column(String(20), default="processing")  # processing | ready | failed
    # when it last went into "processing"; a job lost on a restart times out from here (see is_stuck)
    processing_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True,
                                                              default=lambda: datetime.now(timezone.utc))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


# A job normally takes seconds (fetch timeouts are 10 s, the AI digest at most a few minutes).
# Still "processing" after this long means the job was lost (e.g. the server restarted) or hung.
PROCESSING_TIMEOUT = timedelta(minutes=10)


def start_processing(item: "Item") -> None:
    """Call before enqueueing a job for the item, so the timeout counts from now."""
    item.status = "processing"
    item.processing_since = datetime.now(timezone.utc)


def is_stuck(item: "Item", now: datetime | None = None) -> bool:
    if item.status != "processing":
        return False
    since = item.processing_since or item.created_at
    if since is None:
        return False
    if since.tzinfo is None:  # SQLite gives naive datetimes; we always store UTC
        since = since.replace(tzinfo=timezone.utc)
    return (now or datetime.now(timezone.utc)) - since > PROCESSING_TIMEOUT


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
