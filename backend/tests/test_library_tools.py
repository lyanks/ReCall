"""Item page, duplicate warning, undo delete, rename / merge / delete a topic."""

from datetime import datetime, timedelta, timezone

import pytest

from app.db import SessionLocal
from app.modules.library.links import link_key
from app.modules.library.models import Item, purge_deleted

from test_api import FakeExtractor, app, client, h


@pytest.fixture(autouse=True)
def fake_extractors(monkeypatch):
    monkeypatch.setattr(app.state.ingestion, "extractors", [FakeExtractor()])


def add(u, url, **kw):
    return client.post("/api/items", json={"url": url, **kw}, headers=u)


def test_link_key_treats_forms_of_one_link_as_the_same():
    same = ["https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=42s", "https://youtu.be/dQw4w9WgXcQ?si=abc",
            "https://m.youtube.com/shorts/dQw4w9WgXcQ", "http://youtube.com/watch?feature=share&v=dQw4w9WgXcQ"]
    assert {link_key(u) for u in same} == {"youtube:dQw4w9WgXcQ"}
    assert link_key("https://www.example.com/a/?utm_source=tg#part") == link_key("http://example.com/a")
    assert link_key("https://example.com/a?page=2") != link_key("https://example.com/a?page=3")
    assert link_key("https://example.com/a") != link_key("https://example.com/b")


def test_duplicate_link_is_reported_with_the_saved_material():
    u = h("dup@ucu.edu.ua")
    first = add(u, "https://example.com/dup", topic="Алгоритми").json()
    r = add(u, "https://www.example.com/dup/?utm_source=telegram")
    assert r.status_code == 409
    detail = r.json()["detail"]
    assert detail["code"] == "duplicate" and detail["item"]["id"] == first["id"] and detail["item"]["topic"] == "Алгоритми"
    # the person chose to save it again anyway
    assert add(u, "https://example.com/dup", allow_duplicate=True).status_code == 202
    # another user's library does not count
    assert add(h("dup2@ucu.edu.ua"), "https://example.com/dup").status_code == 202


def test_delete_can_be_undone_and_is_hidden_meanwhile():
    u = h("undo@ucu.edu.ua")
    item = add(u, "https://example.com/undo").json()
    assert client.delete(f"/api/items/{item['id']}", headers=u).status_code == 204
    assert client.get(f"/api/items/{item['id']}", headers=u).status_code == 404
    assert client.get("/api/items", headers=u).json() == []
    assert client.get("/api/topics", headers=u).json() == []
    assert client.get("/api/stats/me", headers=u).json()["items"] == 0
    assert add(u, "https://example.com/undo").status_code == 202  # a deleted one is no duplicate
    # undo: back with everything it had; only its owner can undo
    assert client.post(f"/api/items/{item['id']}/restore", headers=h("other@ucu.edu.ua")).status_code == 404
    back = client.post(f"/api/items/{item['id']}/restore", headers=u)
    assert back.status_code == 200 and back.json()["id"] == item["id"]
    assert len(client.get("/api/items", headers=u).json()) == 2
    assert client.post(f"/api/items/{item['id']}/restore", headers=u).status_code == 404  # not deleted now


def test_deleted_items_are_purged_after_the_undo_window():
    u = h("purge@ucu.edu.ua")
    item = add(u, "https://example.com/purge").json()
    client.delete(f"/api/items/{item['id']}", headers=u)
    with SessionLocal() as db:
        db.get(Item, item["id"]).deleted_at = datetime.now(timezone.utc) - timedelta(minutes=11)
        db.commit()
        assert client.post(f"/api/items/{item['id']}/restore", headers=u).status_code == 404
        assert purge_deleted(db) >= 1
        db.commit()
        assert db.get(Item, item["id"]) is None


def test_item_page_has_the_whole_text():
    u = h("page@ucu.edu.ua")
    item = add(u, "https://example.com/page").json()
    got = client.get(f"/api/items/{item['id']}", headers=u).json()
    assert got["text"].startswith("Big-O with the pizza") and got["text_truncated"] is False
    assert "text" not in client.get("/api/items", headers=u).json()[0]  # lists stay small


def test_rename_merge_and_delete_topic():
    u = h("topicmgmt@ucu.edu.ua")
    a = add(u, "https://example.com/t1", topic="Алгоритми").json()
    b = add(u, "https://example.com/t2", topic="алгоритми і структури").json()
    client.patch(f"/api/items/{a['id']}", json={"study": "learned", "note": "важливо"}, headers=u)

    r = client.post("/api/topics/rename", json={"name": "Алгоритми", "to": "  АСД  "}, headers=u).json()
    assert r == {"name": "АСД", "moved": 1}
    got = client.get(f"/api/items/{a['id']}", headers=u).json()
    assert got["topic"] == "АСД" and got["study"] == "learned" and got["note"] == "важливо"

    # renaming to a name that exists (any case) merges the two topics
    r = client.post("/api/topics/rename", json={"name": "алгоритми і структури", "to": "асд"}, headers=u).json()
    assert r == {"name": "АСД", "moved": 1}
    assert [(t["name"], t["count"], t["learned"]) for t in client.get("/api/topics", headers=u).json()] == [("АСД", 2, 1)]

    # deleting a topic keeps its materials: they go to Unsorted
    r = client.post("/api/topics/delete", json={"name": "АСД"}, headers=u).json()
    assert r == {"name": "Unsorted", "moved": 2}
    assert {i["id"] for i in client.get("/api/items", params={"topic": "Unsorted"}, headers=u).json()} == {a["id"], b["id"]}
    assert client.post("/api/topics/delete", json={"name": "Unsorted"}, headers=u).status_code == 400
    # another user's topic of the same name is untouched
    other = h("topicmgmt2@ucu.edu.ua")
    add(other, "https://example.com/t3", topic="Mine")
    assert client.post("/api/topics/delete", json={"name": "Mine"}, headers=u).json()["moved"] == 0
    assert client.get("/api/topics", headers=other).json()[0]["name"] == "Mine"
