from datetime import UTC, datetime
from typing import Any

from scouts_svc.cleaning import card_id_for, clean_html, split_title, tag_niches
from scouts_svc.sources import gh_repo_to_card, hn_hit_to_card, scout_hackernews

NOW = datetime(2026, 11, 1, tzinfo=UTC)

HN_HIT = {
    "objectID": "41234567",
    "title": "Show HN: Budgetly – a budgeting app for university students",
    "story_text": "<p>I built this because students &amp; parents asked.<br>It splits rent.</p>",
    "url": "https://budgetly.example",
    "created_at": "2026-10-03T12:00:00Z",
    "created_at_i": 1790000000,
    "points": 12,
}


def test_split_title() -> None:
    assert split_title("Show HN: Budgetly – a budgeting app") == ("Budgetly", "a budgeting app")
    assert split_title("Show HN: Something") == ("Something", "Something")


def test_clean_html() -> None:
    assert clean_html("<p>a &amp; b</p><i>c</i>") == "a & b c"
    assert clean_html(None) == ""


def test_card_ids_are_stable() -> None:
    assert card_id_for("https://x.org/1") == card_id_for("https://x.org/1")
    assert card_id_for("https://x.org/1") != card_id_for("https://x.org/2")


def test_hn_hit_to_card() -> None:
    c = hn_hit_to_card(HN_HIT, NOW)
    assert c is not None
    assert c.name == "Budgetly"
    assert str(c.url) == "https://news.ycombinator.com/item?id=41234567"
    assert "students & parents" in c.text and "budgetly.example" in c.text
    assert "education" in c.niche_tags and "finance" in c.niche_tags
    assert c.published_at is not None and c.published_at.isoformat() == "2026-10-03"


def test_github_repo_to_card_skips_forks_and_empty() -> None:
    repo = {
        "name": "notes-app",
        "description": "Local-first notes with sync",
        "html_url": "https://github.com/a/notes-app",
        "topics": ["productivity", "self-hosted"],
        "language": "TypeScript",
        "stargazers_count": 120,
        "created_at": "2025-05-01T00:00:00Z",
        "fork": False,
    }
    c = gh_repo_to_card(repo, NOW)
    assert c is not None and c.source == "github" and "productivity" in c.niche_tags
    assert gh_repo_to_card(repo | {"fork": True}, NOW) is None
    assert gh_repo_to_card(repo | {"description": ""}, NOW) is None


def test_tag_niches_from_topics() -> None:
    assert tag_niches("x", extra=["education"]) == ["education"]


class FakeTools:
    def __init__(self, pages: list[dict[str, Any]]) -> None:
        self.pages = pages
        self.calls: list[dict[str, str]] = []

    async def fetch_json(self, url: str, params: dict[str, str] | None = None) -> Any:
        self.calls.append(params or {})
        return self.pages.pop(0) if self.pages else {"hits": []}


async def test_hackernews_pages_backwards_until_limit() -> None:
    page1 = {"hits": [HN_HIT | {"objectID": str(i), "created_at_i": 2000 - i} for i in range(3)]}
    page2 = {"hits": [HN_HIT | {"objectID": str(10 + i), "created_at_i": 1000 - i} for i in range(3)]}
    tools = FakeTools([page1, page2])
    cards = await scout_hackernews(tools, limit=5)  # type: ignore[arg-type]
    assert len(cards) == 5
    assert "created_at_i<1998" in tools.calls[1]["numericFilters"]


async def test_hackernews_stops_on_empty_source() -> None:
    cards = await scout_hackernews(FakeTools([]), limit=10)  # type: ignore[arg-type]
    assert cards == []


def test_tag_niches_matches_whole_words_only() -> None:
    assert tag_niches("we provide rapid results") == []
    assert tag_niches("An AI agent for students") == ["ai", "education"]
