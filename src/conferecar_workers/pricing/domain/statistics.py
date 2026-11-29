from __future__ import annotations

from decimal import Decimal, ROUND_HALF_UP
from statistics import median
from typing import Literal, Sequence

DEFAULT_TRUSTED_BRANDS: tuple[str, ...] = (
    "Cofap",
    "Nakata",
    "Bosch",
    "Valeo",
    "LuK",
    "Sachs",
    "Mahle",
    "Mann",
    "Tecfil",
    "NGK",
    "Gates",
    "Contitech",
    "Dayco",
    "Cobreq",
    "TRW",
    "Monroe",
)


def filter_trusted_brand(
    title: str,
    brand: str | None,
    trusted_brands: Sequence[str] = DEFAULT_TRUSTED_BRANDS,
) -> str | None:
    """Return the matched trusted brand name (case-insensitive), or None if untrusted."""
    haystack = f"{brand or ''} {title}".lower()
    for candidate in trusted_brands:
        if candidate.lower() in haystack:
            return candidate
    return None


def _percentile(sorted_vals: list[Decimal], p: float) -> Decimal:
    n = len(sorted_vals)
    pos = (n - 1) * p
    low = int(pos)
    high = min(low + 1, n - 1)
    frac = Decimal(str(pos - low))
    return sorted_vals[low] + (sorted_vals[high] - sorted_vals[low]) * frac


def remove_outliers_iqr(prices: Sequence[Decimal]) -> tuple[list[Decimal], list[Decimal]]:
    """
    Split prices into (valid_prices, outlier_prices) using Tukey's 1.5*IQR fences.

    For small samples (n < 4), IQR fences are unstable, so all positive prices are kept.
    """
    clean = sorted(p for p in prices if p > Decimal("0"))
    if len(clean) < 4:
        return clean, []

    q1 = _percentile(clean, 0.25)
    q3 = _percentile(clean, 0.75)
    iqr = q3 - q1

    if iqr == Decimal("0"):
        return clean, []

    lower_fence = q1 - Decimal("1.5") * iqr
    upper_fence = q3 + Decimal("1.5") * iqr

    valid = [p for p in clean if lower_fence <= p <= upper_fence]
    outliers = [p for p in clean if p < lower_fence or p > upper_fence]
    return valid, outliers


def calculate_median(prices: Sequence[Decimal]) -> Decimal:
    """Compute the median of a non-empty price sequence rounded to 2 decimal places."""
    if not prices:
        raise ValueError("Cannot calculate median of an empty price list.")
    value = median(prices)
    return Decimal(value).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def classify_maintenance_tier(total_median_brl: Decimal) -> Literal["LOW", "MEDIUM", "HIGH"]:
    """Classify the 6-item maintenance basket into LOW, MEDIUM, or HIGH tier."""
    if total_median_brl <= Decimal("2800.00"):
        return "LOW"
    if total_median_brl <= Decimal("4800.00"):
        return "MEDIUM"
    return "HIGH"


def calculate_fipe_cash_range(fipe_price_brl: Decimal) -> tuple[Decimal, Decimal]:
    """Compute recommended cash negotiation range (88% to 96% of FIPE), rounded to R$ 100."""
    if fipe_price_brl <= Decimal("0"):
        raise ValueError("FIPE price must be positive.")

    def _round_hundred(value: Decimal) -> Decimal:
        return (value / Decimal("100")).quantize(Decimal("1"), rounding=ROUND_HALF_UP) * Decimal("100")

    min_cash = _round_hundred(fipe_price_brl * Decimal("0.88")).quantize(Decimal("0.01"))
    max_cash = _round_hundred(fipe_price_brl * Decimal("0.96")).quantize(Decimal("0.01"))
    return min_cash, max_cash
