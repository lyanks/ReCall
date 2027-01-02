"""Ingestion pipeline: fetch the source, extract text, assign a topic, ask the LLM for a digest.
Runs as a background job."""

import logging
from collections import Counter
from datetime import datetime, timedelta, timezone

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session, sessionmaker

from ..ai.adapters import NoLLM
from ..ai.ports import LLMClient
from ..files import extract as file_formats
from ..files.ports import FileStore
from ..library.models import ALIVE, Item, content_unknown, expire_stuck, is_upload, purge_deleted
from .ports import ContentExtractor, Extracted, TopicClassifier, TopicExample
from .topics import TEXT_CHARS

log = logging.getLogger(__name__)

UNSORTED = "Unsorted"
# The AI digest sees at most this much text (~3-4k tokens, roughly 6-8 pages), whatever the file's length.
# Search still uses the whole extracted text, which costs no tokens.
AI_INPUT_CHARS = 12_000
# the automatic topic learns from this many of the user's newest filed materials
LEARN_FROM = 400
# A digest that failed is retried by the start-up backfill no sooner than this. Render restarts the server often
# (sleep, deploys), and without a pause every restart would pay for the same failing call again.
# "Refresh" on the card always tries again at once.
DIGEST_RETRY_AFTER = timedelta(days=1)


class IngestionService:
    def __init__(self, extractors: list[ContentExtractor], classifier: TopicClassifier, session_factory: sessionmaker,
                 llm: LLMClient | None = None, files: FileStore | None = None):
        self.files = files
        self.extractors = extractors
        self.classifier = classifier
        self.session_factory = session_factory
        self.llm = llm or NoLLM()

    def detect_type(self, url: str) -> str:
        return self._extractor_for(url).source_type

    def _extractor_for(self, url: str) -> ContentExtractor:
        return next(e for e in self.extractors if e.supports(url))

    def process(self, item_id: int, keep_topic: bool = False) -> None:
        db: Session = self.session_factory()
        try:
            item = db.get(Item, item_id)
            if item is None:
                return
            try:
                ex = self._extract(item)
                if not item.custom_title:
                    item.title = ex.title or item.url
                item.text = ex.text
                item.image_url = ex.image or item.image_url
                if is_upload(item) and item.source_type == "image":
                    item.image_url = item.url  # the uploaded photo is its own preview
                if not keep_topic:
                    item.topic = self.classifier.classify(ex.title, ex.text, self.examples(db, item))
            except Exception:
                log.exception("ingestion failed for item %s", item_id)
                item.status, item.processing_since = "failed", None
                db.commit()
                return
            if is_upload(item) and not item.text:
                # a picture or a scan: only the AI can say what it is, so stay "processing" until it has
                # (otherwise the UI would ask for key phrases a moment before the summary arrives)
                db.commit()
                self._digest(db, item, may_set_topic=not keep_topic)
                item.status, item.processing_since = "ready", None
                db.commit()
                return
            item.status, item.processing_since = "ready", None
            db.commit()
            self._digest(db, item, may_set_topic=not keep_topic)
        finally:
            db.close()

    def examples(self, db: Session, item: Item) -> list[TopicExample]:
        """What the user has already filed, for the automatic topic to learn from."""
        return self.owner_examples(db, item.owner_id, exclude_id=item.id)

    def owner_examples(self, db: Session, owner_id: int, exclude_id: int | None = None) -> list[TopicExample]:
        rows = db.execute(
            select(Item.topic, Item.title, Item.tags, Item.note, Item.keywords, func.substr(Item.text, 1, TEXT_CHARS))
            .where(Item.owner_id == owner_id, Item.id != (exclude_id or -1), ALIVE, Item.topic != UNSORTED,
                   Item.status == "ready")
            .order_by(Item.created_at.desc(), Item.id.desc()).limit(LEARN_FROM)).all()
        return [TopicExample(topic, " ".join([title or "", " ".join(tags or []), note or "", keywords or "", text or ""]))
                for topic, title, tags, note, keywords, text in rows]

    def suggest_topics(self, db: Session, owner_id: int, items: list[Item], n: int = 3) -> dict[int, list[str]]:
        """Up to n likely topics for each item, best first (idea №15, sorting out "Unsorted" one by one).

        The same learned scores as the automatic topic, but without its "only when sure" margin: here the person
        picks, so a close second is worth a button. Topics the words don't point to are filled in with the user's
        biggest topics, so there is always something to press."""
        examples = self.owner_examples(db, owner_id)
        biggest = [t for t, _ in Counter(ex.topic for ex in examples).most_common()]
        scores = getattr(self.classifier, "scores", None)
        result = {}
        for item in items:
            words = " ".join([" ".join(item.tags or []), item.note or "", item.keywords or "", item.summary or "",
                              (item.text or "")[:TEXT_CHARS]])
            picks: list[str] = []
            if scores:
                ranked = sorted(scores(item.title or "", words, examples).items(), key=lambda kv: (-kv[1], kv[0]))
                picks = [t for t, score in ranked if score > 0.5]
            rule = self.classifier.classify(item.title or "", words) if not examples else ""
            for t in ([rule] if rule and rule != UNSORTED else []) + biggest:
                if t not in picks:
                    picks.append(t)
            result[item.id] = picks[:n]
        return result

    def _extract(self, item: Item) -> Extracted:
        if not is_upload(item):
            return self._extractor_for(item.url).extract(item.url)
        blob = self.files.load(item.id) if self.files else None
        if blob is None:
            raise FileNotFoundError(f"no stored file for item {item.id}")
        return file_formats.extract(blob.filename, blob.data)

    def _digest(self, db: Session, item: Item, may_set_topic: bool) -> None:
        """AI summary + key topics. Optional: on any error the item stays as it is (ready, no summary)."""
        if not self.llm.enabled or content_unknown(item):  # nothing to summarise: the user adds key phrases
            return
        try:
            topics = db.scalars(select(Item.topic).where(Item.owner_id == item.owner_id, ALIVE).distinct()).all()
            text, url, image = item.text or "", item.url, None
            if len(text) > AI_INPUT_CHARS:
                text = text[:AI_INPUT_CHARS] + "\n[first part of a longer document]"
            if is_upload(item):
                url = "uploaded file"  # the download link means nothing to the model
                if item.source_type == "image":
                    blob = self.files.load(item.id) if self.files else None
                    if blob is None:
                        return
                    image = (blob.content_type, blob.data)
            kwargs = {"image": image} if image else {}
            d = self.llm.digest(item.title, text, url, item.source_type,
                                [t for t in topics if t != UNSORTED], **kwargs)
        except Exception:
            log.exception("AI digest failed for item %s", item.id)
            try:
                item.digest_failed_at = datetime.now(timezone.utc)
                db.commit()
            except Exception:
                db.rollback()
            return
        item.digest_failed_at = None
        item.summary, item.summary_en = d.summary_uk, d.summary_en
        item.key_topics, item.key_topics_en, item.keywords = d.key_topics, d.key_topics_en, " ".join(d.keywords) or item.title or item.url
        # The keyword rules know only a few subjects; let the model file what they could not.
        if may_set_topic and item.topic == UNSORTED and d.topic:
            item.topic = d.topic
        db.commit()

    def recover(self) -> list[tuple[int, bool]]:
        """Jobs run in-process, so a restart (deploy, Render sleep, crash) loses the queued ones and their items
        would stay "processing" forever. Runs at start-up: items stuck too long become "failed" (also stops a
        file that crashes the server from being retried in a loop); the rest are returned to be queued again
        as (item id, keep_topic). A topic other than Unsorted was chosen by the user or already assigned: keep it."""
        db: Session = self.session_factory()
        try:
            expire_stuck(db)
            purge_deleted(db)  # deletes whose "Undo" time ran out while the server was asleep
            db.commit()
            rows = db.execute(select(Item.id, Item.topic).where(Item.status == "processing", ALIVE)
                              .order_by(Item.id)).all()
            return [(item_id, topic != UNSORTED) for item_id, topic in rows]
        except Exception:
            log.exception("could not look for lost jobs")
            return []
        finally:
            db.close()

    def backfill(self, limit: int = 300) -> None:
        """Digest items that have none yet (saved before the key, or cleared to regenerate). Runs at start-up."""
        if not self.llm.enabled:
            return
        db: Session = self.session_factory()
        try:
            retry_before = datetime.now(timezone.utc) - DIGEST_RETRY_AFTER
            items = db.scalars(select(Item).where(Item.status == "ready", Item.keywords == "", ALIVE,
                                                  or_(Item.digest_failed_at.is_(None),
                                                      Item.digest_failed_at < retry_before))
                               .order_by(Item.id.desc()).limit(limit)).all()
            for item in items:
                self._digest(db, item, may_set_topic=False)
        except Exception:
            log.exception("AI backfill stopped")
        finally:
            db.close()
