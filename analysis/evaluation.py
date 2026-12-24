"""Did a road-safety treatment work? Before/after evaluation and value for money.

A plain before/after comparison flatters treatments, because sites are usually
treated just after a bad spell. Two corrections are applied:
  * the before period uses the shrunk (empirical Bayes) crash estimate;
  * a group of similar untreated sites removes area-wide trends.
The estimator is Hauer's (Observational Before-After Studies in Road Safety,
1997), as used in the Highway Safety Manual. Its usual 95% range is a normal
approximation that is too confident with few crashes, so the range here is exact:
the factors at which seeing this few, or this many, crashes has a 2.5% chance.
"""

from __future__ import annotations

from dataclasses import dataclass

from .screening import ScreenedSite
from .stats import nb_cdf

MIN_COMPARISON_CRASHES = 10


@dataclass(frozen=True)
class Evaluation:
    verdict: str  # REDUCED | INCREASED | NO_CLEAR_CHANGE | NOT_ENOUGH_DATA
    reason: str
    crashes_after: float
    expected_without_treatment: float | None = None
    crash_factor: float | None = None  # below 1 means fewer crashes
    low: float | None = None
    high: float | None = None


def expected_before(site: ScreenedSite, group_size: int) -> tuple[float, float]:
    """Expected crashes before the works, with their variance, for a site screened with years=1."""
    observed, expected, mean = site.crashes, site.expected_per_year, site.group_mean_per_year
    if expected is None or mean is None:
        raise ValueError(site.reason)
    # Posterior variance of a gamma-Poisson estimate: (1 - weight) * expected.
    weight = 1.0 if observed == mean else (observed - expected) / (observed - mean)
    # The group mean is itself an estimate, so the variance never drops to zero.
    return expected, max(1 - weight, 1 / group_size) * expected


def _factor(at_least: float, chance: float, expected: float, shape: float) -> float:
    """The crash factor at which this many crashes, or more, have the given chance."""
    def seen(factor: float) -> float:
        return 1 - nb_cdf(at_least - 1, factor * expected, shape)

    low, high = 0.0, 1.0
    while high < 1000 and seen(high) < chance:
        high *= 2
    for _ in range(50):
        middle = (low + high) / 2
        low, high = (middle, high) if seen(middle) < chance else (low, middle)
    return high


def evaluate(before_expected: float, before_variance: float, after: float,
             comparison_before: float, comparison_after: float) -> Evaluation:
    """Compare crashes after treatment with what was expected without it.

    Before and after windows must be the same length for the comparison group and
    the treated site; the comparison ratio then also absorbs any difference
    between the length of the two windows.
    """
    if min(comparison_before, comparison_after) < MIN_COMPARISON_CRASHES:
        return Evaluation("NOT_ENOUGH_DATA",
                          f"Comparison sites need {MIN_COMPARISON_CRASHES} crashes in each period "
                          f"(have {comparison_before:g} and {comparison_after:g}).", after)
    if before_expected <= 0:
        return Evaluation("NOT_ENOUGH_DATA", "No crash history at the treated site.", after)
    expected = before_expected * comparison_after / comparison_before
    rel_var = (before_variance / before_expected**2
               + 1 / comparison_before + 1 / comparison_after)
    factor = (after / expected) / (1 + rel_var)
    low = _factor(after, 0.025, expected, 1 / rel_var) if after > 0 else 0.0
    high = _factor(after + 1, 0.975, expected, 1 / rel_var)
    if high < 1:
        verdict, reason = "REDUCED", "Crashes fell by more than chance and area trends explain."
    elif low > 1:
        verdict, reason = "INCREASED", "Crashes rose by more than chance and area trends explain."
    else:
        verdict, reason = "NO_CLEAR_CHANGE", "The change is within what chance could produce."
    return Evaluation(verdict, reason, after, expected, factor, low, high)


def present_value(annual_benefit: float, years: int, discount_rate: float) -> float:
    if years <= 0 or discount_rate < 0:
        raise ValueError("years must be positive and discount_rate not negative")
    if discount_rate == 0:
        return annual_benefit * years
    return annual_benefit * (1 - (1 + discount_rate) ** -years) / discount_rate


def benefit_cost_ratio(crashes_per_year: float, crash_factor: float, cost_per_crash: float,
                       build_cost: float, yearly_upkeep: float, years: int,
                       discount_rate: float) -> float:
    if build_cost <= 0:
        raise ValueError("build_cost must be positive")
    benefit = crashes_per_year * (1 - crash_factor) * cost_per_crash
    total_cost = build_cost + present_value(yearly_upkeep, years, discount_rate)
    return present_value(benefit, years, discount_rate) / total_cost
