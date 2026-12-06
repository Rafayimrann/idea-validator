"""Source connectors. Every request goes through M5 (ToolsClient); scouts never touch the internet.

hackernews      Algolia HN Search API, "Show HN" posts (people launching products). Sampled month by
                month (the most-voted posts of each month) so the knowledge base has a real monthly
                time series for trend analysis, not just the last few weeks.
hackernews_ask  "Ask HN" posts: people describing problems and asking for tools. Demand and gap
                evidence. Same platform as hackernews.
github          GitHub REST search API, repositories by topic. Set GITHUB_TOKEN on M5 for 30 req/min.
devto           Dev.to public API, "showdev" / "sideprojects" posts (people launching projects). No key.
producthunt     Product Hunt GraphQL API v2. Needs PRODUCTHUNT_TOKEN on M5; skipped without it.
"""

import logging
import math
import re
from collections.abc import Callable, Coroutine
from datetime import UTC, date, datetime, timedelta
from typing import Any

from contracts import IdeaCard
from scouts_svc.cleaning import card_id_for, clean_html, split_title, tag_niches
from svc_common.http import ServiceError
from svc_common.tools_client import ToolsClient

log = logging.getLogger("scouts")

HN_SEARCH = "https://hn.algolia.com/api/v1/search"  # ranked by popularity within the filters
GH_SEARCH = "https://api.github.com/search/repositories"
DEVTO_ARTICLES = "https://dev.to/api/articles"
PH_GRAPHQL = "https://api.producthunt.com/v2/api/graphql"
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
DEVTO_TAGS = ["showdev", "sideprojects", "buildinpublic"]
MONTHS_BACK = 18
# Recurring community threads and announcements: not people describing a problem.
ASK_HN_SKIP = re.compile(
    r"^(tell hn|launch hn)|who is hiring|who wants to be hired|seeking freelancer|freelancer\?|"
    r"what are you working on|what are you reading|happy (new year|thanksgiving)|\bama\b",
    re.IGNORECASE,
)


def month_windows(now: datetime, months: int) -> list[tuple[int, int]]:
    """[(start_ts, end_ts)] for each of the last `months` calendar months, newest first."""
    out = []
    y, m = now.year, now.month
    end = now
    for _ in range(months):
        start = datetime(y, m, 1, tzinfo=UTC)
        out.append((int(start.timestamp()), int(end.timestamp())))
        end = start
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
    return out


def hn_hit_to_card(hit: dict[str, Any], now: datetime, kind: str = "show") -> IdeaCard | None:
    title = hit.get("title") or ""
    if not title or not hit.get("objectID"):
        return None
    url = f"https://news.ycombinator.com/item?id={hit['objectID']}"
    body = clean_html(hit.get("story_text"))
    product_url = hit.get("url") or ""
    created = hit.get("created_at", "")[:10]
    if kind == "ask":
        if ASK_HN_SKIP.search(title):
            return None
        name = title.removeprefix("Ask HN:").strip()[:300] or title[:300]
        summary, problem, stage = title, body[:2000] or title, "discussion"
    else:
        name, summary = split_title(title)
        problem, stage = "", "launched"
    text = " ".join(x for x in [title + ".", body, f"Website: {product_url}" if product_url else ""] if x)
    return IdeaCard(
        id=card_id_for(url),
        name=name[:300] or title[:300],
        summary=summary[:1000],
        problem=problem,
        niche_tags=tag_niches(title, body),
        stage=stage,
        source="hackernews",
        url=url,  # type: ignore[arg-type]
        published_at=date.fromisoformat(created) if created else None,
        fetched_at=now,
        text=text[:8000],
    )


async def _scout_hn(tools: ToolsClient, limit: int, tag: str, kind: str, min_points: int) -> list[IdeaCard]:
    now = datetime.now(UTC)
    per_month = max(1, math.ceil(limit / MONTHS_BACK))
    cards: list[IdeaCard] = []
    for start, end in month_windows(now, MONTHS_BACK):
        data = await tools.fetch_json(
            HN_SEARCH,
            {
                "tags": tag,
                "hitsPerPage": str(min(per_month, 100)),
                "numericFilters": f"created_at_i>={start},created_at_i<{end},points>={min_points}",
            },
        )
        got = [c for h in data.get("hits", []) if (c := hn_hit_to_card(h, now, kind)) is not None]
        cards.extend(got)
        log.info("hackernews %s: %s -> %d", kind, datetime.fromtimestamp(start, UTC).strftime("%Y-%m"), len(got))
        if len(cards) >= limit:
            break
    return cards[:limit]


async def scout_hackernews(tools: ToolsClient, limit: int) -> list[IdeaCard]:
    return await _scout_hn(tools, limit, "show_hn", "show", min_points=3)


async def scout_hackernews_ask(tools: ToolsClient, limit: int) -> list[IdeaCard]:
    return await _scout_hn(tools, limit, "ask_hn", "ask", min_points=5)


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


def devto_article_to_card(a: dict[str, Any], now: datetime) -> IdeaCard | None:
    title = (a.get("title") or "").strip()
    url = a.get("url") or ""
    if not title or not url.startswith("https://dev.to/"):
        return None
    desc = clean_html(a.get("description"))
    tags: list[str] = a.get("tag_list") or []
    if isinstance(tags, str):
        tags = [t.strip() for t in tags.split(",") if t.strip()]
    published = (a.get("published_timestamp") or a.get("published_at") or "")[:10]
    name, summary = split_title(title)
    text = f"{title}. {desc} Tags: {', '.join(tags)}. Reactions: {a.get('public_reactions_count', 0)}."
    return IdeaCard(
        id=card_id_for(url),
        name=name[:300] or title[:300],
        summary=(desc or summary)[:1000],
        niche_tags=tag_niches(title, desc, extra=tags),
        stage="launched",
        source="devto",
        url=url,  # type: ignore[arg-type]
        published_at=date.fromisoformat(published) if published else None,
        fetched_at=now,
        text=text[:8000],
    )


async def scout_devto(tools: ToolsClient, limit: int) -> list[IdeaCard]:
    now = datetime.now(UTC)
    per_tag = math.ceil(limit / len(DEVTO_TAGS))
    cards: dict[str, IdeaCard] = {}
    for tag in DEVTO_TAGS:
        got = 0
        for page in range(1, 11):
            # top=N: the most-reacted posts of the last N days, so the sample spans the whole period
            params = {"tag": tag, "top": str(MONTHS_BACK * 30), "per_page": "100", "page": str(page)}
            items = await tools.fetch_json(DEVTO_ARTICLES, params)
            if not items:
                break
            for a in items:
                if (a.get("public_reactions_count") or 0) < 3:
                    continue  # skip posts nobody engaged with
                c = devto_article_to_card(a, now)
                if c is not None and str(c.url) not in cards:
                    cards[str(c.url)] = c
                    got += 1
            if got >= per_tag:
                break
        log.info("devto: tag %s -> %d", tag, got)
    return list(cards.values())[:limit]


PH_QUERY = """query Posts($after: String) {
  posts(first: 20, after: $after, order: VOTES) {
    pageInfo { endCursor hasNextPage }
    edges { node { id name tagline description url website createdAt votesCount
      topics(first: 5) { edges { node { name } } } } }
  }
}"""


def ph_node_to_card(n: dict[str, Any], now: datetime) -> IdeaCard | None:
    url = n.get("url") or ""
    name = (n.get("name") or "").strip()
    if not name or not url.startswith("https://"):
        return None
    topics = [e["node"]["name"] for e in (n.get("topics") or {}).get("edges", [])]
    tagline = (n.get("tagline") or "").strip()
    desc = clean_html(n.get("description"))
    return IdeaCard(
        id=card_id_for(url.split("?")[0]),
        name=name[:300],
        summary=tagline[:1000],
        niche_tags=tag_niches(tagline, desc, extra=topics),
        stage="launched",
        source="producthunt",
        url=url.split("?")[0],  # type: ignore[arg-type]
        published_at=date.fromisoformat(n["createdAt"][:10]) if n.get("createdAt") else None,
        fetched_at=now,
        text=f"{name}: {tagline}. {desc} Topics: {', '.join(topics)}. Votes: {n.get('votesCount', 0)}."[:8000],
    )


async def scout_producthunt(tools: ToolsClient, limit: int) -> list[IdeaCard]:
    now = datetime.now(UTC)
    cards: list[IdeaCard] = []
    after: str | None = None
    while len(cards) < limit:
        try:
            data = await tools.fetch_json(PH_GRAPHQL, json_body={"query": PH_QUERY, "variables": {"after": after}})
        except ServiceError as e:
            log.warning("producthunt unavailable (is PRODUCTHUNT_TOKEN set on the tool layer?): %s", e)
            break
        posts = (data.get("data") or {}).get("posts") or {}
        for edge in posts.get("edges", []):
            c = ph_node_to_card(edge.get("node", {}), now)
            if c is not None:
                cards.append(c)
        info = posts.get("pageInfo") or {}
        if not info.get("hasNextPage"):
            break
        after = info.get("endCursor")
    return cards[:limit]


SOURCES: dict[str, Callable[[ToolsClient, int], Coroutine[Any, Any, list[IdeaCard]]]] = {
    "hackernews": scout_hackernews,
    "hackernews_ask": scout_hackernews_ask,
    "github": scout_github,
    "devto": scout_devto,
    "producthunt": scout_producthunt,
}
