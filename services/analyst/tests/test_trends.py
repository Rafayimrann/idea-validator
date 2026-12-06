from datetime import date

import numpy as np
import pytest

from analyst_svc import trends
from analyst_svc.clustering import cluster, top_keywords
from analyst_svc.naming import fallback_name, name_niche
from contracts import LLMResponse


def test_last_months_oldest_first_across_year_boundary() -> None:
    assert trends.last_months(date(2026, 2, 10), 3) == [date(2025, 12, 1), date(2026, 1, 1), date(2026, 2, 1)]


def test_monthly_counts_ignore_out_of_range_and_missing() -> None:
    months = trends.last_months(date(2026, 3, 1), 3)
    counts = trends.monthly_counts(
        [date(2026, 1, 5), date(2026, 1, 20), date(2026, 3, 2), date(2020, 1, 1), None], months
    )
    assert counts == [2, 0, 1]


def test_shares_handle_empty_months() -> None:
    assert trends.shares([1, 0, 2], [4, 0, 4]) == [0.25, 0.0, 0.5]


@pytest.mark.parametrize(
    ("series", "expected_sign"),
    [([0.1, 0.12, 0.14, 0.16, 0.18], 1), ([0.2, 0.18, 0.16, 0.14, 0.12], -1), ([0.1] * 6, 0)],
)
def test_relative_slope_sign(series: list[float], expected_sign: int) -> None:
    s = trends.relative_slope(series)
    assert (s > 0) - (s < 0) == expected_sign


def test_relative_slope_is_relative_to_size() -> None:
    small = trends.relative_slope([0.01, 0.02, 0.03])
    big = trends.relative_slope([0.10, 0.20, 0.30])
    assert small == pytest.approx(big)  # same relative growth, different absolute size
    assert trends.relative_slope([0, 0, 0]) == 0.0
    assert trends.relative_slope([0.1, 0.2]) == 0.0  # too short


def test_classify() -> None:
    assert trends.classify(0.10, supply=5, supply_threshold=50) == "rising"
    assert trends.classify(0.0, supply=80, supply_threshold=50) == "saturated"
    assert trends.classify(0.02, supply=10, supply_threshold=50) == "flat"
    assert trends.classify(0.10, supply=80, supply_threshold=50) == "rising"  # growth wins


def test_gap_score() -> None:
    assert trends.gap_score(demand=1, supply=0, slope=0) == 0.0  # one post is not a gap
    assert trends.gap_score(demand=10, supply=1, slope=0) == 5.0
    assert trends.gap_score(demand=10, supply=1, slope=0.2) == 10.0
    assert trends.gap_score(10, 1, -0.5) == 5.0  # shrinking niches are not penalised twice


def test_percentile() -> None:
    assert trends.percentile([1, 2, 3, 4, 5], 0.5) == 3
    assert trends.percentile([], 0.75) == 0.0


def test_kmeans_separates_clear_groups_and_dissolves_tiny_ones() -> None:
    rng = np.random.default_rng(0)
    centers = np.eye(5)[:3] * 10
    x = np.vstack([c + rng.normal(0, 0.1, (40, 5)) for c in centers] + [np.full((2, 5), 3.0)])
    labels = cluster(x, k=4, min_size=5)
    for g in range(3):
        assert len(set(labels[g * 40 : (g + 1) * 40].tolist())) == 1  # each group in one cluster
    assert len({labels[0], labels[40], labels[80]}) == 3
    assert labels[-1] == -1 and labels[-2] == -1  # 2-point cluster dissolved
    assert (cluster(x, k=4, min_size=5) == labels).all()  # deterministic


def test_too_few_cards_get_no_niche() -> None:
    assert (cluster(np.ones((5, 3))) == -1).all()


def test_top_keywords_prefer_distinctive_words_and_skip_source_words() -> None:
    kws = top_keywords(
        {
            0: ["Show HN: budget tracker for rent", "expense budget planner"],
            1: ["Show HN: piano midi player", "midi keyboard trainer"],
            2: ["Show HN: kubernetes dashboard", "cluster dashboard for kubernetes"],
        }
    )
    assert "budget" in kws[0] and "midi" in kws[1]
    assert "show" not in kws[0] and "hn" not in kws[0]


def test_fallback_name() -> None:
    assert fallback_name(["budget", "tracker", "rent", "x"]) == "Budget Tracker Rent"
    assert fallback_name([]) == "Unnamed niche"


class FakeLLM:
    def __init__(self, text: str) -> None:
        self.text = text

    async def llm(
        self, system: str, user: str, json_schema: object = None, max_tokens: int = 0, **kw: object
    ) -> LLMResponse:
        return LLMResponse(text=self.text, model="llama", tokens_in=1, tokens_out=1, cost_usd=0, latency_ms=1)


async def test_name_niche_uses_model_and_falls_back() -> None:
    good = FakeLLM('{"name": "Student budgeting", "description": "Apps that help students budget."}')
    assert await name_niche(good, ["budget"], ["x"]) == ("Student budgeting", "Apps that help students budget.", "llm")  # type: ignore[arg-type]
    bad = FakeLLM("not json")
    name, _, src = await name_niche(bad, ["budget", "rent"], ["x"])  # type: ignore[arg-type]
    assert (name, src) == ("Budget Rent", "keywords")
    assert (await name_niche(None, ["budget"], []))[2] == "keywords"
