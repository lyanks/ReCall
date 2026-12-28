from datetime import datetime, timedelta, timezone

from fastapi.testclient import TestClient

from app import config
from app.db import SessionLocal
from app.main import app
from app.modules.library.models import Item
from app.modules.reminders.schedule import days_reached, is_due

from test_api import h  # noqa: F401  (also installs the fake extractor fixture)
from test_api import fake_extractors  # noqa: F401

client = TestClient(app)
KYIV = timezone(timedelta(hours=2))  # Europe/Kyiv in winter


def at(y, m, d, hour=12):
    return datetime(y, m, d, hour, tzinfo=KYIV)


def test_review_days_are_calendar_days():
    item = Item(study="review", studied_at=at(2026, 12, 28, 23), review_done=0)
    assert days_reached(item, at(2026, 12, 28, 23, )) == 0
    assert days_reached(item, at(2026, 12, 29, 7)) == 1  # the next morning, not 24 hours later
    assert days_reached(item, at(2026, 12, 31)) == 2
    assert days_reached(item, at(2027, 1, 4)) == 3
    assert days_reached(item, at(2027, 3, 1)) == 3
    assert is_due(item, at(2026, 12, 30))
    item.review_done = 1
    assert not is_due(item, at(2026, 12, 30)) and is_due(item, at(2026, 12, 31))
    item.study = "learned"
    assert not is_due(item, at(2027, 1, 4))


def _mark_review(u, days_ago):
    r = client.post("/api/items", json={"url": f"https://example.com/rev-{days_ago}-{u['Authorization']}"}, headers=u)
    item_id = r.json()["id"]
    client.patch(f"/api/items/{item_id}", json={"study": "review"}, headers=u)
    with SessionLocal() as db:
        db.get(Item, item_id).studied_at = datetime.now(timezone.utc) - timedelta(days=days_ago)
        db.commit()
    return item_id


def test_due_list_and_marking_reviewed():
    u = h("rev@ucu.edu.ua")
    today, yesterday, four = _mark_review(u, 0), _mark_review(u, 1), _mark_review(u, 4)
    due = client.get("/api/reviews/due", headers=u).json()
    assert [i["id"] for i in due] == [four, yesterday]  # the longest waiting first; today's mark is not due yet
    assert [i["review_day"] for i in due] == [3, 1]

    assert client.post(f"/api/reviews/{four}/done", headers=u).json()["study"] == "review"  # the mark stays
    assert [i["id"] for i in client.get("/api/reviews/due", headers=u).json()] == [yesterday]
    # somebody else's material
    assert client.post(f"/api/reviews/{yesterday}/done", headers=h("intruder@ucu.edu.ua")).status_code == 404
    # marking it "review" again starts the days over
    client.patch(f"/api/items/{four}", json={"study": "review"}, headers=u)
    with SessionLocal() as db:
        assert db.get(Item, four).review_done == 0
    assert today not in [i["id"] for i in client.get("/api/reviews/due", headers=u).json()]


def test_cron_endpoint_needs_its_secret(monkeypatch):
    monkeypatch.setattr(config, "REMINDERS_SECRET", "")
    assert client.post("/api/reminders/run").status_code == 404  # off until the secret is set
    monkeypatch.setattr(config, "REMINDERS_SECRET", "s3cret")
    assert client.post("/api/reminders/run", headers={"X-Cron-Secret": "nope"}).status_code == 403
    r = client.post("/api/reminders/run", headers={"X-Cron-Secret": "s3cret"})
    assert r.status_code == 200 and r.json()["telegram"] is False  # no bot token in tests: nothing to send
