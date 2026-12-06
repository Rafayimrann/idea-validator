from datetime import UTC, datetime
from typing import Any

import pytest

from scouts_svc.cleaning import card_id_for, clean_html, split_title, tag_niches
from scouts_svc.sources import (
    devto_article_to_card,
    gh_repo_to_card,
    hn_hit_to_card,
    month_windows,
    ph_node_to_card,
    scout_devto,
    scout_hackernews,
    scout_producthunt,
)
from svc_common.http import ServiceError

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
    def __init__(self, pages: list[Any]) -> None:
        self.pages = pages
        self.calls: list[dict[str, Any]] = []

    async def fetch_json(self, url: str, params: dict[str, str] | None = None, json_body: Any = None) -> Any:
        self.calls.append({"url": url, "params": params or {}, "body": json_body})
        if not self.pages:
            return {"hits": []}
        p = self.pages.pop(0)
        if isinstance(p, Exception):
            raise p
        return p


def test_month_windows_cover_calendar_months() -> None:
    w = month_windows(datetime(2026, 3, 15, tzinfo=UTC), 3)
    starts = [datetime.fromtimestamp(s, UTC).strftime("%Y-%m-%d") for s, _ in w]
    assert starts == ["2026-03-01", "2026-02-01", "2026-01-01"]
    assert w[1][1] == w[0][0]  # contiguous


async def test_hackernews_samples_each_month() -> None:
    page = {"hits": [HN_HIT | {"objectID": str(i)} for i in range(2)]}
    tools = FakeTools([page] * 30)
    cards = await scout_hackernews(tools, limit=36)  # type: ignore[arg-type]
    assert len(cards) == 36  # 18 months x 2
    assert "created_at_i>=" in tools.calls[0]["params"]["numericFilters"]
    assert tools.calls[0]["params"]["tags"] == "show_hn"


async def test_hackernews_stops_on_empty_source() -> None:
    cards = await scout_hackernews(FakeTools([]), limit=10)  # type: ignore[arg-type]
    assert cards == []


def test_ask_hn_is_demand_evidence() -> None:
    c = hn_hit_to_card(HN_HIT | {"title": "Ask HN: Is there a tool to split rent?"}, NOW, kind="ask")
    assert c is not None and c.stage == "discussion" and c.name == "Is there a tool to split rent?"
    assert c.problem


def test_devto_article_to_card() -> None:
    a = {
        "title": "I built Budgetly - a budget app for students",
        "description": "Tracks rent and groceries",
        "url": "https://dev.to/me/budgetly-1abc",
        "tag_list": ["showdev", "react"],
        "published_timestamp": "2026-10-01T10:00:00Z",
        "public_reactions_count": 12,
    }
    c = devto_article_to_card(a, NOW)
    assert c is not None and c.source == "devto" and c.published_at is not None
    assert devto_article_to_card(a | {"url": "https://evil.com/x"}, NOW) is None


async def test_devto_skips_low_engagement() -> None:
    a = {"title": "x thing", "url": "https://dev.to/a/b", "public_reactions_count": 0}
    cards = await scout_devto(FakeTools([[a], []] * 3), limit=10)  # type: ignore[arg-type]
    assert cards == []


def test_producthunt_node_to_card() -> None:
    node = {
        "name": "Budgetly",
        "tagline": "Budgets for students",
        "url": "https://www.producthunt.com/posts/budgetly?utm=x",
        "createdAt": "2026-09-01T00:00:00Z",
        "votesCount": 200,
        "topics": {"edges": [{"node": {"name": "Fintech"}}]},
    }
    c = ph_node_to_card(node, NOW)
    assert c is not None and str(c.url) == "https://www.producthunt.com/posts/budgetly"


async def test_producthunt_without_token_returns_nothing() -> None:
    tools = FakeTools([ServiceError("tools", 502, "upstream 401")])
    assert await scout_producthunt(tools, limit=10) == []  # type: ignore[arg-type]


@pytest.mark.parametrize(
    "title",
    [
        "Ask HN: Who is hiring? (December 2026)",
        "Ask HN: What are you working on?",
        "Tell HN: Azure is down",
        "Ask HN: Who wants to be hired?",
    ],
)
def test_ask_hn_meta_threads_are_skipped(title: str) -> None:
    assert hn_hit_to_card(HN_HIT | {"title": title}, NOW, kind="ask") is None
