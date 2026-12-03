"""Source connectors. Every request goes through M5 (ToolsClient); scouts never touch the internet.

hackernews: Algolia HN Search API, "Show HN" posts (people launching products), paged backwards in
            time with created_at_i so we can go beyond the 1,000-hit page limit.
github:     GitHub REST search API, repositories by topic. Set GITHUB_TOKEN on M5 for 30 req/min.
"""

import logging
from collections.abc import Callable, Coroutine
from datetime import UTC, date, datetime, timedelta
from typing import Any

from contracts import IdeaCard
from scouts_svc.cleaning import card_id_for, clean_html, split_title, tag_niches
from svc_common.tools_client import ToolsClient

log = logging.getLogger("scouts")

HN_SEARCH = "https://hn.algolia.com/api/v1/search_by_date"
GH_SEARCH = "https://api.github.com/search/repositories"
GH_TOPICS = [
    "productivity",
    "education",
    "developer-tools",
    "saas",
    "self-hosted",
    "personal-finance",
    "health",
    "e-commerce",
    "llm",
    "data-visualization",
    "automation",
    "privacy",
]


def hn_hit_to_card(hit: dict[str, Any], now: datetime) -> IdeaCard | None:
    title = hit.get("title") or ""
    if not title or not hit.get("objectID"):
        return None
    url = f"https://news.ycombinator.com/item?id={hit['objectID']}"
    name, summary = split_title(title)
    body = clean_html(hit.get("story_text"))
    product_url = hit.get("url") or ""
    text = " ".join(x for x in [title + ".", body, f"Website: {product_url}" if product_url else ""] if x)
    created = hit.get("created_at", "")[:10]
    return IdeaCard(
        id=card_id_for(url),
        name=name[:300] or title[:300],
        summary=summary[:1000],
        niche_tags=tag_niches(title, body),
        stage="launched",
        source="hackernews",
        url=url,  # type: ignore[arg-type]
        published_at=date.fromisoformat(created) if created else None,
        fetched_at=now,
        text=text[:8000],
    )


async def scout_hackernews(tools: ToolsClient, limit: int, min_points: int = 3) -> list[IdeaCard]:
    now = datetime.now(UTC)
    cards: list[IdeaCard] = []
    cursor = int(now.timestamp())
    while len(cards) < limit:
        data = await tools.fetch_json(
            HN_SEARCH,
            {"tags": "show_hn", "hitsPerPage": "100", "numericFilters": f"created_at_i<{cursor},points>={min_points}"},
        )
        hits = data.get("hits", [])
        if not hits:
            break
        for hit in hits:
            c = hn_hit_to_card(hit, now)
            if c is not None:
                cards.append(c)
        cursor = min(int(h["created_at_i"]) for h in hits)
        log.info("hackernews: %d cards so far", len(cards))
    return cards[:limit]


def gh_repo_to_card(repo: dict[str, Any], now: datetime) -> IdeaCard | None:
    desc = (repo.get("description") or "").strip()
    if not desc or repo.get("fork") or repo.get("archived"):
        return None
    url = repo["html_url"]
    topics: list[str] = repo.get("topics") or []
    text = (
        f"{repo['name']}: {desc} Topics: {', '.join(topics)}. "
        f"Language: {repo.get('language') or 'n/a'}. Stars: {repo.get('stargazers_count', 0)}."
    )
    return IdeaCard(
        id=card_id_for(url),
        name=repo["name"][:300],
        summary=desc[:1000],
        niche_tags=tag_niches(desc, extra=topics),
        stage="open_source",
        source="github",
        url=url,
        published_at=date.fromisoformat(repo["created_at"][:10]),
        fetched_at=now,
        text=text[:8000],
    )


async def scout_github(tools: ToolsClient, limit: int, since_days: int = 730) -> list[IdeaCard]:
    now = datetime.now(UTC)
    since = (now - timedelta(days=since_days)).date().isoformat()
    per_topic = max(10, limit // len(GH_TOPICS) + 1)
    cards: dict[str, IdeaCard] = {}
    for topic in GH_TOPICS:
        page = 1
        got = 0
        while got < per_topic and page <= 3:
            data = await tools.fetch_json(
                GH_SEARCH,
                {
                    "q": f"topic:{topic} created:>{since} stars:>20",
                    "sort": "stars",
                    "order": "desc",
                    "per_page": "50",
                    "page": str(page),
                },
            )
            items = data.get("items", [])
            if not items:
                break
            for repo in items:
                c = gh_repo_to_card(repo, now)
                if c is not None and str(c.url) not in cards:
                    cards[str(c.url)] = c
                    got += 1
            page += 1
        log.info("github: topic %s -> %d", topic, got)
        if len(cards) >= limit:
            break
    return list(cards.values())[:limit]


SOURCES: dict[str, Callable[[ToolsClient, int], Coroutine[Any, Any, list[IdeaCard]]]] = {
    "hackernews": scout_hackernews,
    "github": scout_github,
}
