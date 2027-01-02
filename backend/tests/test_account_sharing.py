"""Sorting out Unsorted (№15), sharing a topic (№23), export and account deletion (№24)."""

import io
import json
import zipfile

import pytest

from app.db import SessionLocal
from app.modules.library.models import Item, TopicShare
from app.modules.identity.models import User

from test_api import FakeExtractor, app, client, h


@pytest.fixture(autouse=True)
def fake_extractors(monkeypatch):
    monkeypatch.setattr(app.state.ingestion, "extractors", [FakeExtractor()])


def add(u, url, **kw):
    r = client.post("/api/items", json={"url": url, **kw}, headers=u)
    assert r.status_code == 202, r.text
    return r.json()


def patch(u, item, **body):
    return client.patch(f"/api/items/{item['id']}", json=body, headers=u).json()


# ---- №15 ----

def test_sort_queue_suggests_the_topic_the_words_point_to():
    u = h("sort@ucu.edu.ua")
    for n in range(3):
        patch(u, add(u, f"https://example.com/graph{n}"), topic="Дискретна математика", tags=["графи", "дерева"])
        patch(u, add(u, f"https://example.com/hist{n}"), topic="Історія України", tags=["гетьманщина", "козаки"])
    loose = patch(u, add(u, "https://example.com/loose"), topic="Unsorted", tags=["графи", "дерева"])
    q = client.get("/api/topics/sort", headers=u).json()
    assert q["total"] == 1 and [c["item"]["id"] for c in q["cards"]] == [loose["id"]]
    picks = q["cards"][0]["suggestions"]
    assert picks[0] == "Дискретна математика" and "Історія України" in picks and len(picks) <= 3
    # filing it empties the queue
    patch(u, loose, topic=picks[0])
    assert client.get("/api/topics/sort", headers=u).json() == {"total": 0, "cards": []}


def test_sort_queue_without_topics_yet():
    u = h("sort-new@ucu.edu.ua")
    patch(u, add(u, "https://example.com/first"), topic="Unsorted")
    q = client.get("/api/topics/sort", headers=u).json()
    assert q["total"] == 1  # Big-O text: the fixed rules still offer Algorithms
    assert q["cards"][0]["suggestions"] == ["Algorithms"]


# ---- №23 ----

def test_share_is_off_until_turned_on_and_hides_notes():
    u = h("share@ucu.edu.ua")
    client.patch("/api/me", json={"name": "Уляна"}, headers=u)
    item = add(u, "https://example.com/s1", topic="ООП")
    patch(u, item, note="моя приватна нотатка", tags=["solid"])
    assert client.get("/api/topics/share", params={"name": "ООП"}, headers=u).json()["token"] is None
    assert client.get("/api/topics", headers=u).json()[0]["shared"] is False

    token = client.post("/api/topics/share", json={"name": "ООП"}, headers=u).json()["token"]
    assert token and client.post("/api/topics/share", json={"name": "ООП"}, headers=u).json()["token"] == token
    assert client.get("/api/topics", headers=u).json()[0]["shared"] is True

    page = client.get(f"/api/shared/{token}")  # no sign-in
    assert page.status_code == 200
    body = page.json()
    assert body["topic"] == "ООП" and body["owner"] == "Уляна" and len(body["items"]) == 1
    assert "note" not in body["items"][0] and "приватна" not in page.text and body["items"][0]["tags"] == ["solid"]
    assert "text" not in body["items"][0]

    # switched off: the old link is dead, and a new link is a new address
    assert client.post("/api/topics/unshare", json={"name": "ООП"}, headers=u).status_code == 204
    assert client.get(f"/api/shared/{token}").status_code == 404
    again = client.post("/api/topics/share", json={"name": "ООП"}, headers=u).json()["token"]
    assert again != token and client.get(f"/api/shared/{token}").status_code == 404


def test_share_rules():
    u, other = h("share2@ucu.edu.ua"), h("share3@ucu.edu.ua")
    add(u, "https://example.com/r1", topic="Графи")
    assert client.post("/api/topics/share", json={"name": "Unsorted"}, headers=u).status_code == 400
    assert client.post("/api/topics/share", json={"name": "Графи"}, headers=other).status_code == 404  # not theirs
    token = client.post("/api/topics/share", json={"name": "Графи"}, headers=u).json()["token"]
    # another user's unshare does nothing to it
    client.post("/api/topics/unshare", json={"name": "Графи"}, headers=other)
    assert client.get(f"/api/shared/{token}").status_code == 200
    # rename keeps the link; delete switches it off
    client.post("/api/topics/rename", json={"name": "Графи", "to": "Теорія графів"}, headers=u)
    assert client.get(f"/api/shared/{token}").json()["topic"] == "Теорія графів"
    client.post("/api/topics/delete", json={"name": "Теорія графів"}, headers=u)
    assert client.get(f"/api/shared/{token}").status_code == 404
    assert client.get("/api/shared/short").status_code == 404


# ---- №24 ----

def test_export_has_everything_and_only_mine():
    u = h("export@ucu.edu.ua")
    item = add(u, "https://example.com/e1", topic="Алгоритми")
    patch(u, item, note="важливе на 12-й хвилині", tags=["big-o"])
    add(u, "https://example.com/e2", topic="Unsorted")
    add(h("export-other@ucu.edu.ua"), "https://example.com/not-mine")
    up = client.post("/api/items/upload", files={"file": ("конспект.txt", "Мій конспект про графи".encode(), "text/plain")},
                     data={"topic": "Алгоритми"}, headers=u)
    assert up.status_code == 202, up.text

    r = client.get("/api/me/export", headers=u)
    assert r.status_code == 200 and r.headers["content-type"] == "application/zip"
    assert "recall-export-" in r.headers["content-disposition"]
    z = zipfile.ZipFile(io.BytesIO(r.content))
    data = json.loads(z.read("recall.json"))
    assert data["format"] == "recall-export" and data["topics"] == ["Алгоритми"]
    urls = [i["url"] for i in data["items"]]
    assert "https://example.com/e1" in urls and "https://example.com/not-mine" not in urls
    e1 = next(i for i in data["items"] if i["url"] == "https://example.com/e1")
    assert e1["note"] == "важливе на 12-й хвилині" and e1["tags"] == ["big-o"] and e1["text"]
    f = next(i for i in data["items"] if i["file"])
    assert z.read(f["file"]).decode() == "Мій конспект про графи"
    marks = z.read("bookmarks.html").decode()
    assert "<H3>Алгоритми</H3>" in marks and "<H3>Без теми</H3>" in marks and "not-mine" not in marks
    assert client.get("/api/me/export").status_code == 401


def test_delete_account_removes_everything_and_needs_the_word():
    u = h("bye@ucu.edu.ua")
    add(u, "https://example.com/b1", topic="ООП")
    client.post("/api/topics/share", json={"name": "ООП"}, headers=u)
    client.post("/api/items/upload", files={"file": ("a.txt", b"hello world text", "text/plain")}, headers=u)
    keep = h("stay@ucu.edu.ua")
    kept = add(keep, "https://example.com/stay")
    uid = client.get("/api/me", headers=u).json()["id"]

    assert client.post("/api/me/delete", json={"confirm": "yes"}, headers=u).status_code == 400
    assert client.post("/api/me/delete", json={"confirm": "DELETE"}).status_code == 401
    assert len(client.get("/api/items", headers=u).json()) == 2  # nothing happened yet

    assert client.post("/api/me/delete", json={"confirm": "DELETE"}, headers=u).status_code == 204
    with SessionLocal() as db:
        assert db.get(User, uid) is None
        assert db.query(Item).filter(Item.owner_id == uid).count() == 0
        assert db.query(TopicShare).filter(TopicShare.owner_id == uid).count() == 0
    # the other user is untouched
    assert [i["id"] for i in client.get("/api/items", headers=keep).json()] == [kept["id"]]
    # signing in again with the same identity starts an empty profile
    assert client.get("/api/items", headers=u).json() == []
