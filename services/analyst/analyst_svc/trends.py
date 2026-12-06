"""Pure functions for monthly series, trend slope, niche status and gap scoring (no I/O)."""

import os
from collections.abc import Iterable
from datetime import date

RISING_SLOPE = float(os.environ.get("RISING_SLOPE", "0.04"))  # share grows >= 4 % per month
SATURATED_MAX_SLOPE = float(os.environ.get("SATURATED_MAX_SLOPE", "0.01"))
SATURATED_SUPPLY_PCTL = float(os.environ.get("SATURATED_SUPPLY_PCTL", "0.75"))
SLOPE_MONTHS = 12


def month_floor(d: date) -> date:
    return date(d.year, d.month, 1)


def last_months(today: date, n: int) -> list[date]:
    """The first day of each of the last n months, oldest first, ending with today's month."""
    out = []
    y, m = today.year, today.month
    for _ in range(n):
        out.append(date(y, m, 1))
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
    return list(reversed(out))


def monthly_counts(dates: Iterable[date | None], months: list[date]) -> list[int]:
    idx = {m: i for i, m in enumerate(months)}
    counts = [0] * len(months)
    for d in dates:
        if d is None:
            continue
        i = idx.get(month_floor(d))
        if i is not None:
            counts[i] += 1
    return counts


def shares(niche_counts: list[int], total_counts: list[int]) -> list[float]:
    """Niche launches as a share of all launches that month. Sampling a fixed number of posts per
    month (as the scouts do) does not bias a share, so the slope of the share is a fair trend."""
    return [(n / t if t else 0.0) for n, t in zip(niche_counts, total_counts, strict=True)]


def relative_slope(series: list[float]) -> float:
    """Least-squares slope of the series divided by its mean: relative change per month.
    0.05 means the niche's share grows by about 5 % of its own size each month."""
    n = len(series)
    if n < 3:
        return 0.0
    mean_y = sum(series) / n
    if mean_y == 0:
        return 0.0
    mean_x = (n - 1) / 2
    sxx = sum((i - mean_x) ** 2 for i in range(n))
    sxy = sum((i - mean_x) * (y - mean_y) for i, y in enumerate(series))
    return round((sxy / sxx) / mean_y, 4)


def percentile(values: list[int], q: float) -> float:
    if not values:
        return 0.0
    s = sorted(values)
    pos = q * (len(s) - 1)
    lo = int(pos)
    hi = min(lo + 1, len(s) - 1)
    return s[lo] + (s[hi] - s[lo]) * (pos - lo)


def classify(slope: float, supply: int, supply_threshold: float) -> str:
    """rising: the niche's share is growing. saturated: many products and no growth. flat: the rest."""
    if slope >= RISING_SLOPE:
        return "rising"
    if supply >= supply_threshold and slope <= SATURATED_MAX_SLOPE:
        return "saturated"
    return "flat"


def gap_score(demand: int, supply: int, slope: float) -> float:
    """More people asking than products answering, boosted when the niche is growing."""
    if demand < 2:
        return 0.0
    return round((demand / (supply + 1)) * (1 + max(slope, 0.0) * 5), 4)
