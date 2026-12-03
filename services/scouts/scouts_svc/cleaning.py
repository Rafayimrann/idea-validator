"""Turn raw source records into IdeaCards: strip HTML, build stable ids, tag niches."""

import hashlib
import html
import re

# Keyword -> niche tag. A first pass only; M7 (Phase 2) learns real niches by clustering.
NICHE_KEYWORDS: dict[str, tuple[str, ...]] = {
    "devtools": (
        "developer",
        "api",
        "cli",
        "sdk",
        "debug",
        "ci/cd",
        "github",
        "code review",
        "ide",
        "devops",
        "kubernetes",
    ),
    "ai": ("llm", "gpt", "ai", "machine learning", "agent", "embedding", "rag", "neural"),
    "education": ("student", "learn", "course", "teacher", "school", "university", "tutor", "flashcard"),
    "productivity": ("productivity", "todo", "notes", "calendar", "task", "workflow", "focus"),
    "finance": ("finance", "budget", "invoice", "accounting", "payment", "expense", "tax", "bank"),
    "health": ("health", "fitness", "medical", "sleep", "mental", "diet", "workout"),
    "data": ("database", "analytics", "dashboard", "sql", "etl", "data pipeline", "postgres"),
    "security": ("security", "privacy", "encryption", "auth", "password", "vulnerability"),
    "ecommerce": ("shop", "store", "ecommerce", "e-commerce", "seller", "marketplace", "shopify"),
    "media": ("video", "podcast", "music", "image", "photo", "design", "game"),
}

_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")


def clean_html(text: str | None) -> str:
    if not text:
        return ""
    text = re.sub(r"<p>|<br\s*/?>", "\n", text, flags=re.I)
    text = _TAG_RE.sub(" ", text)
    return _WS_RE.sub(" ", html.unescape(text)).strip()


def card_id_for(url: str) -> str:
    """Deterministic id from the URL, so re-fetching the same item gives the same id."""
    return "card_" + hashlib.sha1(url.encode(), usedforsecurity=False).hexdigest()[:12]


_NICHE_RES: dict[str, re.Pattern[str]] = {
    tag: re.compile(r"\b(" + "|".join(re.escape(w) for w in words) + r")(?:s|es|ing|ed)?\b")
    for tag, words in NICHE_KEYWORDS.items()
}


def tag_niches(*texts: str, extra: list[str] | None = None) -> list[str]:
    """Whole-word keyword match (so "ide" does not match "provide")."""
    blob = " ".join(texts).lower()
    tags = {tag for tag, rx in _NICHE_RES.items() if rx.search(blob)}
    for t in extra or []:
        t = t.lower()
        for tag, words in NICHE_KEYWORDS.items():
            if t == tag or t in words:
                tags.add(tag)
    return sorted(tags)


def split_title(title: str) -> tuple[str, str]:
    """'Show HN: Budgetly – budgeting for students' -> ('Budgetly', 'budgeting for students')."""
    t = re.sub(r"^(show|launch)\s+hn\s*:\s*", "", title.strip(), flags=re.I)
    for sep in (" – ", " — ", " - ", ": ", ", "):
        if sep in t:
            name, rest = t.split(sep, 1)
            if 0 < len(name) <= 60:
                return name.strip(), rest.strip()
    return t[:80].strip(), t.strip()
