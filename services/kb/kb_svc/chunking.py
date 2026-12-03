"""Split card text into overlapping word windows. Every chunk keeps its card id: card_x#c0, card_x#c1..."""

import hashlib
import re

from contracts import IdeaCard

MAX_WORDS = 120
OVERLAP = 20


def card_text(card: IdeaCard) -> str:
    """The text that is chunked and embedded: name and one-liner first, then the body."""
    head = f"{card.name}. {card.summary}".strip()
    parts = [head]
    if card.problem:
        parts.append(f"Problem: {card.problem}")
    if card.customer:
        parts.append(f"Customer: {card.customer}")
    if card.text and card.text not in head:
        parts.append(card.text)
    return re.sub(r"\s+", " ", "\n".join(parts)).strip()


def content_hash(card: IdeaCard) -> str:
    return hashlib.sha256(card_text(card).encode()).hexdigest()


def chunk_text(text: str, max_words: int = MAX_WORDS, overlap: int = OVERLAP) -> list[str]:
    if overlap >= max_words:
        raise ValueError("overlap must be smaller than max_words")
    words = text.split()
    if not words:
        return []
    chunks = []
    start = 0
    while True:
        chunks.append(" ".join(words[start : start + max_words]))
        if start + max_words >= len(words):
            break
        start += max_words - overlap
    return chunks


def chunk_card(card: IdeaCard) -> list[tuple[str, int, str]]:
    """[(chunk_id, idx, text)] for one card."""
    return [(f"{card.id}#c{i}", i, t) for i, t in enumerate(chunk_text(card_text(card)))]
