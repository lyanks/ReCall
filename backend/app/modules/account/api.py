"""The user's whole account: download everything (idea №24) and delete the account for good.

This module sits on top of the others (identity, library, files, telegram, analytics) and is the only one that
touches all of their tables, so none of them has to know about the rest.
"""

import html
import json
import os
import tempfile
import zipfile
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import delete, select
from sqlalchemy.orm import Session
from starlette.background import BackgroundTask

from ...db import get_db
from ..analytics.models import Event
from ..files.api import safe_name
from ..files.models import StoredFile
from ..identity.api import current_user
from ..identity.models import User
from ..library.models import ALIVE, Item, TopicShare, is_upload
from ..telegram.models import TelegramCode, TelegramLink

router = APIRouter(prefix="/me", tags=["account"])

UNSORTED = "Unsorted"
EXPORT_VERSION = 1


def _item_json(item: Item, file_path: str | None) -> dict:
    return {
        "title": item.title or item.url, "url": item.url if not file_path else "", "file": file_path or "",
        "source": item.source_type, "topic": "" if item.topic == UNSORTED else item.topic,
        "tags": item.tags or [], "note": item.note or "", "summary": item.summary or "",
        "summary_en": item.summary_en or "", "key_topics": item.key_topics or [],
        "saved_at": item.created_at.isoformat(), "text": item.text or "",
    }


def _bookmarks(items: list[Item]) -> str:
    """Netscape bookmark file: every browser imports it (Chrome, Firefox, Safari: "Import bookmarks")."""
    by_topic: dict[str, list[Item]] = {}
    for i in items:
        if not is_upload(i):
            by_topic.setdefault(i.topic, []).append(i)
    out = ["<!DOCTYPE NETSCAPE-Bookmark-file-1>", '<META HTTP-EQUIV="Content-Type" CONTENT="text/html; charset=UTF-8">',
           "<TITLE>ReCall</TITLE>", "<H1>ReCall</H1>", "<DL><p>"]
    for topic in sorted(by_topic, key=lambda t: (t == UNSORTED, t.lower())):
        out.append(f"  <DT><H3>{html.escape('Без теми' if topic == UNSORTED else topic)}</H3>")
        out.append("  <DL><p>")
        for i in by_topic[topic]:
            added = int(i.created_at.replace(tzinfo=i.created_at.tzinfo or timezone.utc).timestamp())
            out.append(f'    <DT><A HREF="{html.escape(i.url)}" ADD_DATE="{added}">{html.escape(i.title or i.url)}</A>')
            if i.note:
                out.append(f"    <DD>{html.escape(i.note)}")
        out.append("  </DL><p>")
    out.append("</DL><p>")
    return "\n".join(out) + "\n"


@router.get("/export", response_class=FileResponse,
            responses={200: {"content": {"application/zip": {}}, "description": "recall-export-<date>.zip"}})
def export_library(user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Everything the user saved, as one ZIP: recall.json (all materials with topics, tags, notes, summaries and
    the extracted text), bookmarks.html (links grouped by topic, for importing into a browser) and files/ (the
    uploaded files themselves)."""
    items = db.scalars(select(Item).where(Item.owner_id == user.id, ALIVE)
                       .order_by(Item.created_at, Item.id)).all()
    fd, path = tempfile.mkstemp(prefix="recall-export-", suffix=".zip")
    os.close(fd)
    try:
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
            records = []
            for i in items:
                file_path = None
                if is_upload(i):
                    stored = db.scalar(select(StoredFile).where(StoredFile.item_id == i.id))
                    if stored is not None:
                        file_path = f"files/{i.id}-{safe_name(stored.filename)}"
                        z.writestr(file_path, stored.data)  # one file in memory at a time (≤ a few MB)
                        db.expunge(stored)
                records.append(_item_json(i, file_path))
            account = {"name": user.name, "email": user.email, "login": user.login,
                       "created_at": user.created_at.isoformat()}
            z.writestr("recall.json", json.dumps({
                "format": "recall-export", "version": EXPORT_VERSION,
                "exported_at": datetime.now(timezone.utc).isoformat(), "account": account,
                "topics": sorted({i.topic for i in items if i.topic != UNSORTED}, key=str.lower),
                "items": records}, ensure_ascii=False, indent=2))
            z.writestr("bookmarks.html", _bookmarks(list(items)))
    except Exception:
        os.unlink(path)
        raise
    name = f"recall-export-{datetime.now(timezone.utc):%Y-%m-%d}.zip"
    return FileResponse(path, media_type="application/zip", filename=name, background=BackgroundTask(os.unlink, path))


DELETE_WORD = "DELETE"


class DeleteAccount(BaseModel):
    confirm: str  # must be "DELETE": a request sent by mistake deletes nothing


@router.post("/delete", status_code=status.HTTP_204_NO_CONTENT)
def delete_account(body: DeleteAccount, user: User = Depends(current_user), db: Session = Depends(get_db)):
    """Delete the account and everything in it for good: materials, uploaded files, shared links, the linked
    Telegram chat and usage events. There is no undo. The sign-in itself (Firebase) is removed by the browser
    right after this, with a fresh sign-in; see Settings."""
    if body.confirm != DELETE_WORD:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, {"code": "confirm", "message": f'Send confirm="{DELETE_WORD}"'})
    uid = user.id
    # explicit deletes, child tables first: SQLite (tests, local) does not enforce ON DELETE CASCADE
    db.execute(delete(StoredFile).where(StoredFile.owner_id == uid))
    db.execute(delete(TopicShare).where(TopicShare.owner_id == uid))
    db.execute(delete(Item).where(Item.owner_id == uid))
    db.execute(delete(TelegramCode).where(TelegramCode.user_id == uid))
    db.execute(delete(TelegramLink).where(TelegramLink.user_id == uid))
    db.execute(delete(Event).where(Event.user_id == uid))
    db.execute(delete(User).where(User.id == uid))
    db.commit()
