"""Share a topic through a view-only link (idea №23).

Off until the owner turns it on for a topic; the owner can switch the link off at any time, and a new link gets a
new token, so an old link never comes back to life. The page behind the link shows titles, sources, summaries and
the owner's key phrases, never their personal notes. It needs no account.
"""

import secrets
from datetime import datetime

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from ...db import get_db
from ..identity.api import current_user
from ..identity.models import User
from .models import ALIVE, Item, TopicShare

UNSORTED = "Unsorted"
SHARED_MAX = 500  # a topic bigger than this shows its newest 500 behind the link

router = APIRouter(tags=["sharing"])


class ShareState(BaseModel):
    name: str
    token: str | None = None  # None = not shared


class ShareRef(BaseModel):
    name: str = Field(min_length=1, max_length=120)


def _share(db: Session, owner_id: int, name: str) -> TopicShare | None:
    return db.scalar(select(TopicShare).where(TopicShare.owner_id == owner_id, TopicShare.topic == name))


@router.get("/topics/share", response_model=ShareState)
def share_state(name: str = Query(min_length=1, max_length=120), user: User = Depends(current_user),
                db: Session = Depends(get_db)):
    share = _share(db, user.id, name)
    return ShareState(name=name, token=share.token if share else None)


@router.post("/topics/share", response_model=ShareState)
def share_topic(body: ShareRef, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Turn the view-only link on (or return the one that is on)."""
    if body.name == UNSORTED:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Unsorted can't be shared")
    if not db.scalar(select(Item.id).where(Item.owner_id == user.id, Item.topic == body.name, ALIVE).limit(1)):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Topic not found")
    share = _share(db, user.id, body.name)
    if share is None:
        share = TopicShare(owner_id=user.id, topic=body.name, token=secrets.token_urlsafe(16))
        db.add(share)
        db.commit()
    return ShareState(name=body.name, token=share.token)


@router.post("/topics/unshare", status_code=status.HTTP_204_NO_CONTENT)
def unshare_topic(body: ShareRef, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Switch the link off: whoever has it sees "link switched off" from now on."""
    db.execute(delete(TopicShare).where(TopicShare.owner_id == user.id, TopicShare.topic == body.name))
    db.commit()


class SharedItem(BaseModel):
    """A material as a visitor sees it: no note, no extracted text, no internal state."""
    source_type: str
    url: str
    title: str
    summary: str = ""
    summary_en: str = ""
    key_topics: list[str] = []
    key_topics_en: list[str] = []
    tags: list[str] = []
    image_url: str = ""
    created_at: datetime


class SharedTopic(BaseModel):
    topic: str
    owner: str  # the name the owner gave in Settings
    items: list[SharedItem]


@router.get("/shared/{token}", response_model=SharedTopic)
def shared_topic(token: str, db: Session = Depends(get_db)):
    """The public, read-only page behind a shared link. No sign-in."""
    share = db.scalar(select(TopicShare).where(TopicShare.token == token)) if 8 <= len(token) <= 64 else None
    if share is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, {"code": "share_off", "message": "This link is switched off."})
    owner = db.get(User, share.owner_id)
    items = db.scalars(select(Item).where(Item.owner_id == share.owner_id, Item.topic == share.topic, ALIVE,
                                          Item.status != "processing")
                       .order_by(Item.created_at.desc(), Item.id.desc()).limit(SHARED_MAX)).all()
    return SharedTopic(topic=share.topic, owner=(owner.name if owner else "") or "", items=[
        SharedItem(source_type=i.source_type, url=i.url, title=i.title or i.url, summary=i.summary or "",
                   summary_en=i.summary_en or "", key_topics=i.key_topics or [], key_topics_en=i.key_topics_en or [],
                   tags=i.tags or [], image_url=i.image_url or "", created_at=i.created_at) for i in items])
