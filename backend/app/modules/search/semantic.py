"""SemanticSearch: search by meaning across languages through the LLMClient port.

Why not embeddings: the Anthropic API has no embeddings endpoint, a second vendor (e.g. Voyage) means a second
key, and a local multilingual model does not fit a 512 MB free instance. A student's library is small (tens to
hundreds of items), so we send compact cards (title, topic, AI summary, keywords) to a small fast Claude model
and let it pick the relevant ones. When libraries grow, a pgvector adapter can replace this behind the same port.
"""

import dataclasses
import hashlib
import json
import logging
import threading
import time
from collections import OrderedDict
from typing import Sequence

from ..ai.ports import Card, LLMClient
from .ports import Hit, SearchDoc, SearchIndex

log = logging.getLogger(__name__)

MAX_CARDS = 200  # newest items first; ~100 tokens each
# The same query over the same library gets the same answer, so we keep the model's picks for a while instead of
# paying for the call again (a repeated search, going back to the results, another tab). The key covers every
# card the model sees, so adding, editing or deleting a material is a new key and old answers are never served.
CACHE_TTL = 10 * 60  # seconds
CACHE_SIZE = 500  # entries, the oldest go first


class PickCache:
    """Small in-memory LRU with a time limit. Lives in the server process: a restart (Render sleep) empties it."""

    def __init__(self, ttl: float = CACHE_TTL, size: int = CACHE_SIZE, clock=time.monotonic):
        self.ttl, self.size, self.clock = ttl, size, clock
        self._data: OrderedDict[str, tuple[float, list[int]]] = OrderedDict()
        self._lock = threading.Lock()

    @staticmethod
    def key(query: str, cards: Sequence[Card]) -> str:
        normal = " ".join(query.lower().split())
        payload = json.dumps([normal, [dataclasses.astuple(c) for c in cards]], ensure_ascii=False)
        return hashlib.sha256(payload.encode()).hexdigest()

    def get(self, key: str) -> list[int] | None:
        with self._lock:
            hit = self._data.get(key)
            if hit is None:
                return None
            if self.clock() - hit[0] > self.ttl:
                del self._data[key]
                return None
            self._data.move_to_end(key)
            return list(hit[1])

    def put(self, key: str, ids: list[int]) -> None:
        with self._lock:
            self._data[key] = (self.clock(), list(ids))
            self._data.move_to_end(key)
            while len(self._data) > self.size:
                self._data.popitem(last=False)


class SemanticSearch:
    def __init__(self, llm: LLMClient, fallback: SearchIndex, cache: PickCache | None = None):
        self.llm = llm
        self.fallback = fallback
        self.cache = cache or PickCache()

    def search(self, query: str, docs: Sequence[SearchDoc]) -> list[Hit]:
        keyword_hits = self.fallback.search(query, docs)
        if not self.llm.enabled or not docs:
            return keyword_hits
        newest = sorted(docs, key=lambda d: d.id, reverse=True)[:MAX_CARDS]
        cards = [Card(d.id, d.title, d.topic, d.summary or d.text[:300], f"{d.tags} {d.note} {d.keywords}".strip()) for d in newest]
        key = self.cache.key(query, cards)
        ids = self.cache.get(key)
        if ids is None:
            try:
                ids = self.llm.pick_relevant(query, cards)
            except Exception:
                log.exception("semantic search failed, using keyword results")
                return keyword_hits  # not cached: the next search asks the model again
            self.cache.put(key, ids)

        by_id = {d.id: d for d in docs}
        kw = {h.id: h for h in keyword_hits}
        hits = [
            Hit(i, 1000.0 - n, kw[i].snippet if i in kw else (by_id[i].summary or by_id[i].text[:200]))
            for n, i in enumerate(ids)
        ]
        # Keyword matches the model left out still count (exact names, URLs), after the semantic ones.
        picked = set(ids)
        hits += [h for h in keyword_hits if h.id not in picked]
        return hits
