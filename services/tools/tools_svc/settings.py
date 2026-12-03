import os
from dataclasses import dataclass, field


def _csv(name: str, default: str) -> list[str]:
    return [x.strip().lower() for x in os.environ.get(name, default).split(",") if x.strip()]


@dataclass(frozen=True)
class Settings:
    # Only these hosts (and their subdomains) can be fetched. Phase 1 sources + the LLM API.
    allowed_domains: list[str] = field(
        default_factory=lambda: _csv("ALLOWED_DOMAINS", "hn.algolia.com,hacker-news.firebaseio.com,api.github.com")
    )
    user_agent: str = os.environ.get(
        "USER_AGENT", "IdeaValidator-StudentProject/0.1 (+https://github.com/your-org/idea-validator)"
    )
    cache_ttl_s: int = int(os.environ.get("FETCH_CACHE_TTL_S", "21600"))
    min_interval_s: float = float(os.environ.get("FETCH_MIN_INTERVAL_S", "1.0"))
    timeout_s: float = float(os.environ.get("FETCH_TIMEOUT_S", "20"))
    max_bytes: int = int(os.environ.get("FETCH_MAX_BYTES", str(2_000_000)))
    redis_url: str | None = os.environ.get("REDIS_URL") or None
    github_token: str | None = os.environ.get("GITHUB_TOKEN") or None
    # LLM connector
    llm_provider: str = os.environ.get("LLM_PROVIDER", "anthropic")
    llm_model: str = os.environ.get("LLM_MODEL", "claude-opus-5-5")
    llm_effort: str = os.environ.get("LLM_EFFORT", "low")
    anthropic_api_key: str | None = os.environ.get("ANTHROPIC_API_KEY") or None


def get_settings() -> Settings:
    return Settings()
