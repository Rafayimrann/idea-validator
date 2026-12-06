import os
from dataclasses import dataclass, field


def _csv(name: str, default: str) -> list[str]:
    return [x.strip().lower() for x in os.environ.get(name, default).split(",") if x.strip()]


def _rates(name: str, default: str) -> dict[str, float]:
    """ "host=requests_per_second,host2=..." -> {host: rate}."""
    out: dict[str, float] = {}
    for part in _csv(name, default):
        host, _, rate = part.partition("=")
        if host and rate:
            out[host] = float(rate)
    return out


@dataclass(frozen=True)
class Settings:
    # Only these hosts (and their subdomains) can be fetched.
    allowed_domains: list[str] = field(
        default_factory=lambda: _csv(
            "ALLOWED_DOMAINS", "hn.algolia.com,hacker-news.firebaseio.com,api.github.com,dev.to,api.producthunt.com"
        )
    )
    # Official APIs whose own API terms govern automated use; robots.txt (meant for crawlers of
    # web pages) is not checked for them. Everything else must pass robots.txt. See DDR 0006.
    robots_exempt: list[str] = field(
        default_factory=lambda: _csv("ROBOTS_EXEMPT", "api.github.com,api.producthunt.com,hacker-news.firebaseio.com")
    )
    user_agent: str = os.environ.get(
        "USER_AGENT", "IdeaValidator-StudentProject/0.2 (+https://github.com/your-org/idea-validator)"
    )
    cache_ttl_s: int = int(os.environ.get("FETCH_CACHE_TTL_S", "21600"))
    # Token bucket per domain: steady requests per second, plus a small burst.
    domain_rates: dict[str, float] = field(
        default_factory=lambda: _rates(
            "DOMAIN_RATES", "hn.algolia.com=2,api.github.com=0.4,dev.to=1,api.producthunt.com=0.5"
        )
    )
    default_rate: float = float(os.environ.get("DEFAULT_DOMAIN_RATE", "1"))
    burst: int = int(os.environ.get("DOMAIN_BURST", "3"))
    timeout_s: float = float(os.environ.get("FETCH_TIMEOUT_S", "20"))
    max_bytes: int = int(os.environ.get("FETCH_MAX_BYTES", str(2_000_000)))
    max_retries: int = int(os.environ.get("FETCH_MAX_RETRIES", "3"))
    redis_url: str | None = os.environ.get("REDIS_URL") or None
    github_token: str | None = os.environ.get("GITHUB_TOKEN") or None
    producthunt_token: str | None = os.environ.get("PRODUCTHUNT_TOKEN") or None
    # Hosted model (Groq, OpenAI-compatible API)
    llm_provider: str = os.environ.get("LLM_PROVIDER", "groq")
    llm_model: str = os.environ.get("LLM_MODEL", "openai/gpt-oss-120b")
    # Reasoning models (gpt-oss, qwen3) think before answering, and the thinking counts against
    # max_tokens and the daily quota. "low" keeps it short; empty sends nothing (non-reasoning models).
    llm_reasoning_effort: str = os.environ.get("LLM_REASONING_EFFORT", "low").strip()
    llm_base_url: str = os.environ.get("LLM_BASE_URL", "https://api.groq.com/openai/v1")
    groq_api_key: str | None = os.environ.get("GROQ_API_KEY") or None
    # Free-tier limits differ per model and change over time: set them from your Groq console.
    llm_rpm: int = int(os.environ.get("LLM_RPM", "30"))
    llm_tpm: int = int(os.environ.get("LLM_TPM", "8000"))
    llm_cache_ttl_s: int = int(os.environ.get("LLM_CACHE_TTL_S", str(7 * 24 * 3600)))
    # Price per million tokens (input, output) used to report cost. The free tier costs 0; set these
    # to the paid-tier prices to report what the same traffic would cost.
    llm_price_in: float = float(os.environ.get("LLM_PRICE_IN_PER_M", "0"))
    llm_price_out: float = float(os.environ.get("LLM_PRICE_OUT_PER_M", "0"))


def get_settings() -> Settings:
    return Settings()
