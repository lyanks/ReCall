from dataclasses import dataclass
from typing import Protocol, Sequence


@dataclass
class Extracted:
    title: str
    text: str
    image: str = ""  # preview picture (thumbnail / og:image), "" if none


class ContentExtractor(Protocol):
    """Port: one adapter per source type (web page, YouTube, PDF)."""

    source_type: str

    def supports(self, url: str) -> bool: ...
    def extract(self, url: str) -> Extracted: ...


@dataclass
class TopicExample:
    """One material the user has already filed: its topic and its words (title, tags, note, start of the text)."""

    topic: str
    text: str


class TopicClassifier(Protocol):
    """Port: picks a topic without AI. KeywordTopicClassifier = fixed rules for six subjects;
    LearnedTopicClassifier = learns from the user's own filed materials (examples), rules as a fallback.
    The LLM digest may still file what these leave in Unsorted."""

    def classify(self, title: str, text: str, examples: Sequence[TopicExample] = ()) -> str: ...
