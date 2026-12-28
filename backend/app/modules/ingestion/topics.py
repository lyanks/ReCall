"""Automatic topics without AI, learned from the user's own library.

The fixed rules (KeywordTopicClassifier) know six English subjects, so most materials of a UCU student
("Дискретна математика", "Історія України", "ООП") ended up in Unsorted. This adapter looks at the materials the
user has already filed: which words keep coming up in each of their topics, and how specific those words are to
that topic. A new material goes to the topic it shares the most specific words with, but only when that topic
clearly wins; otherwise the fixed rules decide, and failing those it stays Unsorted. No network, no tokens.
"""

import math
import re
from collections import Counter
from typing import Sequence

from .ports import TopicClassifier, TopicExample

UNSORTED = "Unsorted"

# Words that say nothing about the subject: they appear in lectures of every course.
_STOP = set("""
a an the of on in to for and or with about that this these those is are was were be been it its by from at as
my i me you we our your they he she not no but if so do does did can will would could should has have had
what which who how why when where there here than then also just more most very into over under out up down
all any some each other such only own same new one two three first second part video lecture lesson course
week class page site http https www com org net html php youtube youtu watch pdf docx pptx file
і й та а але або чи що як це той ця цей ці де коли там тут вже ще не ні так також лише тільки дуже
в у на з із зі до по про від для за під над між через при без після перед біля
я ти він вона воно ми ви вони мене тебе його її нас вас їх мій моя моє мої твій наш ваш свій
бути є був була було були буде можна треба потрібно який яка яке які котрий
лекція лекції лекцій урок уроку заняття частина частини тема теми курс курсу пара відео сторінка
""".split())
_WORD = re.compile(r"[^\W\d_]{3,}", re.UNICODE)  # letters only, 3+ (drops numbers, "лекція_5", "ii")

TEXT_CHARS = 3000  # from each material: title, tags, note, AI keywords and the start of its text


def root(word: str) -> str:
    """Crude stem for Ukrainian and English: "алгоритми"/"алгоритмів" -> "алгори", "graphs" -> "graph"."""
    if len(word) >= 7:
        return word[:6]
    if len(word) >= 5:
        return word[:-1]
    return word


def terms(text: str) -> set[str]:
    return {root(w) for w in _WORD.findall(text.lower()) if w not in _STOP}


class LearnedTopicClassifier:
    """TopicClassifier that learns from the user's filed materials, with fixed rules as a fallback."""

    MIN_SCORE = 2.0  # below this the overlap is chance (one shared word with a small topic scores ~1.8)
    MARGIN = 1.35  # the winner must beat the runner-up by this factor, or we don't guess

    def __init__(self, fallback: TopicClassifier):
        self.fallback = fallback

    def classify(self, title: str, text: str, examples: Sequence[TopicExample] = ()) -> str:
        return self.learned(title, text, examples) or self.fallback.classify(title, text)

    def scores(self, title: str, text: str, examples: Sequence[TopicExample]) -> dict[str, float]:
        by_topic: dict[str, list[set[str]]] = {}
        for ex in examples:
            if ex.topic and ex.topic != UNSORTED:
                by_topic.setdefault(ex.topic, []).append(terms(ex.text))
        if not by_topic:
            return {}
        total = sum(len(v) for v in by_topic.values())
        seen_in = Counter(t for sets in by_topic.values() for s in sets for t in s)  # in how many materials
        head = terms(title)
        body = head | terms(text[:TEXT_CHARS])

        result = {}
        for topic, sets in by_topic.items():
            n = len(sets)
            df = Counter(t for s in sets for t in s)
            score = 0.0
            for t in body:
                d = df.get(t, 0)
                if not d or (n >= 5 and d < 2):  # in a bigger topic, a word seen in one material is chance
                    continue
                specific = math.log((total + 1) / (seen_in[t] + 0.5))  # ~0 for words every material has
                score += (d / n) * specific * (2 if t in head else 1)
            # the topic's own name in the title is a strong hint ("Дискретна математика: графи" -> that topic)
            name = terms(topic)
            if name:
                score += 2.5 * len(name & head) / len(name) + 1.0 * len((name & body) - head) / len(name)
            result[topic] = score
        return result

    def learned(self, title: str, text: str, examples: Sequence[TopicExample]) -> str:
        ranked = sorted(self.scores(title, text, examples).items(), key=lambda kv: -kv[1])
        if not ranked or ranked[0][1] < self.MIN_SCORE:
            return ""
        if len(ranked) > 1 and ranked[0][1] < self.MARGIN * ranked[1][1]:
            return ""  # two topics fit about equally: better Unsorted than the wrong shelf
        return ranked[0][0]
