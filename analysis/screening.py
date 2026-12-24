"""Network screening: which sites have more crashes than similar sites?

Method: Highway Safety Manual (1st ed., 2010 draft of April 2009), section
4.4.2.6, "Excess Predicted Average Crash Frequency Using Method of Moments".
Every site is pulled towards the mean of its reference population, by an amount
set by how noisy that population is. A site with one unlucky year therefore does
not jump to the top of the list.

One deliberate difference: callers pass crash TOTALS for the study period, and
the result is divided by years afterwards. The Poisson noise term (variance =
mean) holds for counts, not for annual averages. ``adjust`` itself is the
manual's equation 4-14 and is tested against its published worked example.

Known limits (HSM Exhibit 4-49): traffic volume is not accounted for, and some
regression to the mean may remain.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass
from statistics import fmean, variance

from .stats import gamma_sf

MIN_REFERENCE_SITES = 5
MIN_REFERENCE_CRASHES = 10
LIKELY = 0.90


@dataclass(frozen=True)
class SiteCount:
    site_id: str
    reference_group: str
    crashes: float


@dataclass(frozen=True)
class ScreenedSite:
    site_id: str
    reference_group: str
    crashes: float
    observed_per_year: float
    expected_per_year: float | None
    group_mean_per_year: float | None
    excess_per_year: float | None
    probability_above_group: float | None
    status: str  # PRIORITY | WATCH | TYPICAL | NOT_ENOUGH_DATA
    reason: str


def adjust(observed: float, mean: float, var: float) -> float:
    """HSM equation 4-14, with the shrinkage weight capped at 1."""
    if var <= 0:
        return mean
    return observed + min(1.0, mean / var) * (mean - observed)


def _classify(excess: float, probability: float | None) -> tuple[str, str]:
    if probability is None:
        return "TYPICAL", "Differences within this group are no larger than chance."
    if excess > 0 and probability >= LIKELY:
        chance = "More than 99%" if probability > 0.99 else f"{probability:.0%}"
        return "PRIORITY", f"{chance} likely to be worse than similar sites."
    if excess > 0:
        return "WATCH", "Above similar sites, but chance could explain it."
    return "TYPICAL", "At or below the average for similar sites."


def screen(sites: list[SiteCount], years: float) -> list[ScreenedSite]:
    """Rank sites by excess crashes per year. Unrankable sites come last."""
    if years <= 0:
        raise ValueError("years must be positive")
    groups: dict[str, list[SiteCount]] = defaultdict(list)
    for site in sites:
        groups[site.reference_group].append(site)

    out: list[ScreenedSite] = []
    for name, members in groups.items():
        counts = [m.crashes for m in members]
        if len(members) < MIN_REFERENCE_SITES or sum(counts) < MIN_REFERENCE_CRASHES:
            reason = (
                f"Group '{name}' has {len(members)} sites and {sum(counts):g} crashes; "
                f"{MIN_REFERENCE_SITES} sites and {MIN_REFERENCE_CRASHES} crashes are needed."
            )
            out += [
                ScreenedSite(m.site_id, name, m.crashes, m.crashes / years,
                             None, None, None, None, "NOT_ENOUGH_DATA", reason)
                for m in members
            ]
            continue
        mean, var = fmean(counts), variance(counts)
        for m in members:
            expected = adjust(m.crashes, mean, var)
            probability = None
            if var > mean:  # gamma prior fitted by moments, then updated by the count
                rate = mean / (var - mean)
                probability = gamma_sf(mean, mean * rate + m.crashes, rate + 1)
            excess = (expected - mean) / years
            status, reason = _classify(excess, probability)
            out.append(
                ScreenedSite(m.site_id, name, m.crashes, m.crashes / years, expected / years,
                             mean / years, excess, probability, status, reason)
            )
    return sorted(
        out,
        key=lambda s: (s.excess_per_year is None, -(s.excess_per_year or 0), -s.crashes, s.site_id),
    )


def epdo_score(counts: dict[str, int], costs: dict[str, float]) -> float:
    """Severity-weighted score (HSM equations 4-4 and 4-5).

    ``costs`` must be the crash costs the jurisdiction itself has endorsed.
    """
    base = costs.get("damage_only", 0)
    if base <= 0:
        raise ValueError("a positive damage_only cost is required")
    missing = [s for s, n in counts.items() if n and s not in costs]
    if missing:
        raise ValueError(f"no cost given for: {', '.join(sorted(missing))}")
    return sum(n * costs[s] / base for s, n in counts.items() if n)
