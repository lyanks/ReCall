from datetime import datetime, timezone
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, Field, HttpUrl, StringConstraints
from sqlalchemy import func, select, update
from sqlalchemy.orm import Session

from ...db import get_db
from ..analytics.service import log_event
from ..identity.api import current_user
from ..identity.models import User
from ..search.ports import SearchDoc
from .links import link_key
from .models import (ALIVE, SOCIAL, UNDO_WINDOW, Item, content_unknown, expire_stuck, is_upload, mark_processing,
                     purge_deleted)

router = APIRouter(prefix="/items", tags=["library"])


NOTE_MAX = 2000

Tag = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=60)]


class ItemCreate(BaseModel):
    url: HttpUrl
    topic: str | None = Field(None, max_length=120, description="Chosen by the user while adding; empty = automatic")
    allow_duplicate: bool = Field(False, description="Save even if the library already has this link")


class ItemUpdate(BaseModel):
    title: str | None = Field(None, max_length=300, description="Empty = back to the title from the source")
    topic: str | None = Field(None, min_length=1, max_length=120)
    tags: list[Tag] | None = Field(None, max_length=15)
    note: str | None = Field(None, max_length=NOTE_MAX, description="The user's own note; empty removes it")
    study: Literal["new", "review", "learned"] | None = Field(None, description="Exam prep mark")


def needs_tags(item: Item) -> bool:
    """A TikTok/Instagram post whose content we could not read: ask the user for a few key phrases."""
    if item.status == "processing" or item.tags:
        return False
    if is_upload(item):  # a scan or a photo the AI could not read (or no AI configured)
        return item.status == "failed" or not (item.text or item.summary or item.summary_en)
    return item.status == "failed" and item.source_type in SOCIAL or content_unknown(item)


class ItemOut(BaseModel):
    id: int
    source_type: str
    url: str
    title: str
    topic: str
    status: str
    snippet: str
    summary: str = ""
    summary_en: str = ""
    key_topics: list[str] = []
    key_topics_en: list[str] = []
    image_url: str = ""
    tags: list[str] = []
    needs_tags: bool = False
    note: str = ""
    study: str = "new"  # new | review | learned
    created_at: datetime


class ItemDetail(ItemOut):
    """One material on its own page: also the whole extracted text."""
    text: str = ""
    text_truncated: bool = False


# the item page shows the extracted text; a 30-page PDF is ~100k characters, more is not worth sending
DETAIL_TEXT_MAX = 150_000


def to_out(item: Item, snippet: str | None = None) -> ItemOut:
    snippet = item.text[:200] if snippet is None else snippet
    return ItemOut(id=item.id, source_type=item.source_type, url=item.url, title=item.title or item.url,
                   topic=item.topic, status=item.status, snippet=snippet, summary=item.summary or "",
                   summary_en=item.summary_en or "", key_topics=item.key_topics or [], tags=item.tags or [],
                   key_topics_en=item.key_topics_en or [], image_url=item.image_url or "",
                   needs_tags=needs_tags(item), note=item.note or "", study=item.study or "new",
                   created_at=item.created_at)


def find_duplicate(db: Session, owner_id: int, url: str) -> Item | None:
    """The user's material with the same link (see link_key), newest first. Uploads never count."""
    key = link_key(url)
    rows = db.execute(select(Item.id, Item.url).where(Item.owner_id == owner_id, ALIVE)
                      .order_by(Item.created_at.desc(), Item.id.desc())).all()
    found = next((item_id for item_id, u in rows if link_key(u) == key), None)
    return db.get(Item, found) if found else None


@router.post("", response_model=ItemOut, status_code=status.HTTP_202_ACCEPTED,
             responses={409: {"description": "The library already has this link (detail.item is that material)"}})
def add_item(body: ItemCreate, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Saves the link and returns at once (202); text extraction runs in the background.
    A link the library already has gets 409 with the existing material, unless allow_duplicate is set."""
    ingestion = request.app.state.ingestion
    url = str(body.url)
    if not body.allow_duplicate and (dup := find_duplicate(db, user.id, url)):
        raise HTTPException(status.HTTP_409_CONFLICT, {"code": "duplicate", "message": "This link is already saved.",
                                                       "item": to_out(dup).model_dump(mode="json")})
    topic = (body.topic or "").strip()
    item = Item(owner_id=user.id, url=url, source_type=ingestion.detect_type(url), title=url, topic=topic or "Unsorted")
    db.add(item)
    log_event(db, user.id, "add_item")
    db.commit()
    # a topic the user chose while adding wins over the automatic one
    request.app.state.tasks.enqueue(ingestion.process, item.id, bool(topic))
    return to_out(item)


class TopicOut(BaseModel):
    name: str
    count: int
    sources: dict[str, int]
    latest: datetime
    learned: int = 0  # exam prep progress
    review: int = 0


topics_router = APIRouter(prefix="/topics", tags=["library"])


@topics_router.get("", response_model=list[TopicOut])
def list_topics(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """The user's topics with item counts, for the library grid and the topic picker."""
    rows = db.execute(
        select(Item.topic, Item.source_type, func.count(), func.max(Item.created_at))
        .where(Item.owner_id == user.id, ALIVE).group_by(Item.topic, Item.source_type)
    ).all()
    topics: dict[str, TopicOut] = {}
    for name, source, count, latest in rows:
        t = topics.setdefault(name, TopicOut(name=name, count=0, sources={}, latest=latest))
        t.count += count
        t.sources[source] = count
        t.latest = max(t.latest, latest)
    marks = db.execute(
        select(Item.topic, Item.study, func.count())
        .where(Item.owner_id == user.id, ALIVE, Item.study.in_(("learned", "review"))).group_by(Item.topic, Item.study)
    ).all()
    for name, study, count in marks:
        setattr(topics[name], study, count)
    return sorted(topics.values(), key=lambda t: (-t.count, t.name.lower()))


class TopicRef(BaseModel):
    name: str = Field(min_length=1, max_length=120)


@topics_router.post("/study/reset", status_code=status.HTTP_204_NO_CONTENT)
def reset_study(body: TopicRef, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Start the topic's exam prep over: clears every "learned" / "review" mark in it."""
    db.execute(update(Item).where(Item.owner_id == user.id, Item.topic == body.name)
               .values(study="", studied_at=None))
    db.commit()


UNSORTED = "Unsorted"


class TopicRename(TopicRef):
    to: str = Field(min_length=1, max_length=120)


class TopicChange(BaseModel):
    name: str
    moved: int


@topics_router.post("/rename", response_model=TopicChange)
def rename_topic(body: TopicRename, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Rename a topic in one step. If a topic with the new name exists, the two are merged.
    Materials keep their notes, tags and exam prep marks."""
    to = " ".join(body.to.split())
    if not to:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Empty topic name")
    # "algorithms" -> the existing "Algorithms": a merge, not a second topic that differs only in case
    existing = db.scalars(select(Item.topic).where(Item.owner_id == user.id, ALIVE).distinct()).all()
    to = next((t for t in existing if t.lower() == to.lower() and t != body.name), to)
    moved = db.execute(update(Item).where(Item.owner_id == user.id, Item.topic == body.name).values(topic=to)).rowcount
    db.commit()
    return TopicChange(name=to, moved=moved or 0)


@topics_router.post("/delete", response_model=TopicChange)
def delete_topic(body: TopicRef, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Remove a topic. Its materials are NOT deleted: they move to Unsorted ("Без теми") with their notes and marks."""
    if body.name == UNSORTED:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Unsorted is not a topic of its own")
    moved = db.execute(update(Item).where(Item.owner_id == user.id, Item.topic == body.name)
                       .values(topic=UNSORTED)).rowcount
    db.commit()
    return TopicChange(name=UNSORTED, moved=moved or 0)


@router.get("", response_model=list[ItemOut])
def list_items(
    request: Request,
    q: str | None = None,
    topic: str | None = None,
    limit: int | None = Query(None, ge=1, le=100, description="Only the N most recently added"),
    user: User = Depends(current_user),
    db: Session = Depends(get_db),
):
    if expire_stuck(db, user.id):
        db.commit()
    stmt = select(Item).where(Item.owner_id == user.id, ALIVE)
    if topic:
        stmt = stmt.where(Item.topic == topic)
    if q and q.strip():
        log_event(db, user.id, "search")
        db.commit()
        items = {i.id: i for i in db.scalars(stmt)}
        docs = [SearchDoc(i.id, i.title, i.topic, i.url, i.text, i.summary or "", i.keywords or "", " ".join(i.tags or []),
                          i.note or "") for i in items.values()]
        hits = request.app.state.search.search(q, docs)[: limit or 50]
        return [to_out(items[h.id], snippet=h.snippet) for h in hits]
    stmt = stmt.order_by(Item.created_at.desc(), Item.id.desc())
    if limit:
        stmt = stmt.limit(limit)
    return [to_out(i) for i in db.scalars(stmt)]


def _own(item_id: int, user: User, db: Session, deleted: bool = False) -> Item:
    """The user's item; a deleted one only when deleted=True (to undo the delete)."""
    item = db.get(Item, item_id)
    if item is None or item.owner_id != user.id or (item.deleted_at is not None) != deleted:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Item not found")
    return item


@router.get("/{item_id}", response_model=ItemDetail)
def get_item(item_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """One material with its whole extracted text, for the item page."""
    item = _own(item_id, user, db)
    text = item.text or ""
    return ItemDetail(**to_out(item).model_dump(), text=text[:DETAIL_TEXT_MAX], text_truncated=len(text) > DETAIL_TEXT_MAX)


@router.post("/{item_id}/refresh", response_model=ItemOut, status_code=status.HTTP_202_ACCEPTED)
def refresh_item(item_id: int, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Fetch the source again (e.g. after the extractor got better)."""
    item = _own(item_id, user, db)
    mark_processing(item)
    db.commit()
    request.app.state.tasks.enqueue(request.app.state.ingestion.process, item.id, True)
    return to_out(item)


@router.patch("/{item_id}", response_model=ItemOut)
def update_item(item_id: int, body: ItemUpdate, request: Request, user: User = Depends(current_user), db: Session = Depends(get_db)):
    item = _own(item_id, user, db)
    if body.topic is not None:
        item.topic = body.topic.strip()
    if body.title is not None:
        title = " ".join(body.title.split())
        item.custom_title = bool(title)
        if title:
            item.title = title
        else:  # back to the source's own title
            mark_processing(item)
            db.commit()
            request.app.state.tasks.enqueue(request.app.state.ingestion.process, item.id, True)
    if body.tags is not None:
        seen, tags = set(), []
        for t in body.tags:  # keep order, drop duplicates (case-insensitive)
            if t.lower() not in seen:
                seen.add(t.lower())
                tags.append(t)
        item.tags = tags
    if body.note is not None:
        # keep the user's line breaks, drop trailing spaces and runs of blank lines
        lines = [ln.rstrip() for ln in body.note.strip().splitlines()]
        item.note = "\n".join(ln for n, ln in enumerate(lines) if ln or (n and lines[n - 1]))
    if body.study is not None:
        item.study = "" if body.study == "new" else body.study
        item.studied_at = None if body.study == "new" else datetime.now(timezone.utc)
    db.commit()
    return to_out(item)


@router.delete("/{item_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_item(item_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Hides the item at once; it (and its uploaded file) is removed for good after UNDO_WINDOW,
    so POST /items/{id}/restore can still bring it back."""
    item = _own(item_id, user, db)
    item.deleted_at = datetime.now(timezone.utc)
    purge_deleted(db)  # a good moment to drop the ones whose undo time is over
    db.commit()


@router.post("/{item_id}/restore", response_model=ItemOut)
def restore_item(item_id: int, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Undo a delete made less than UNDO_WINDOW ago."""
    item = _own(item_id, user, db, deleted=True)
    deleted_at = item.deleted_at if item.deleted_at.tzinfo else item.deleted_at.replace(tzinfo=timezone.utc)  # SQLite
    if datetime.now(timezone.utc) - deleted_at > UNDO_WINDOW:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Item not found")
    item.deleted_at = None
    db.commit()
    return to_out(item)
