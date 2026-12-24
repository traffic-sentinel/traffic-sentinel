"""Test the ranking and the before/after method on real crashes (New York City).

    python -m scripts.validate_open_data > docs/validation.json

No East African crash records with locations are public, so this uses the largest
open set we found: NYPD Motor Vehicle Collisions, NYC Open Data h9gi-nx95.
Totals per junction are read from the API; no crash record is stored. Uses the same
functions as the product. Findings and limits: docs/VALIDATION.md.

2020 is left out (pandemic). 2024 onwards is left out because street names changed
format during 2024, so junctions can no longer be matched by name.
"""

from __future__ import annotations

import json
import math
import random
import sys
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor

import httpx

from analysis.evaluation import evaluate, expected_before
from analysis.screening import SiteCount, screen

URL = "https://data.cityofnewyork.us/resource/h9gi-nx95.json"
JUNCTION = "on_street_name,cross_street_name,borough"
KNOWN = "on_street_name IS NOT NULL AND cross_street_name IS NOT NULL AND borough IS NOT NULL"
INJURY = "(number_of_persons_injured>0 OR number_of_persons_killed>0)"
PAGE = 50_000
PERIODS = [((2017, 2018, 2019), (2021, 2022, 2023)), ((2017, 2018), (2022, 2023)),
           ((2018,), (2019,)), ((2022,), (2023,))]


def fetch(where: str) -> Counter:
    """Crashes per junction. The order of the two street names does not matter."""
    out: Counter = Counter()
    for offset in range(0, 100 * PAGE, PAGE):
        reply = httpx.get(URL, timeout=120, params={
            "$select": f"{JUNCTION},count(*) as n", "$where": f"{KNOWN} AND {where}",
            "$group": JUNCTION, "$order": JUNCTION, "$limit": PAGE, "$offset": offset})
        reply.raise_for_status()
        rows = reply.json()
        for r in rows:
            streets = sorted(" ".join(r[f].upper().split()) for f in ("on_street_name", "cross_street_name"))
            out[(r["borough"], *streets)] += int(r["n"])
        if len(rows) < PAGE:
            return out
    raise SystemExit("More pages than expected.")


def naive(before: int, after: int) -> str:
    """The usual mistake: raw counts, no correction for selection or area trends."""
    n, low = before + after, min(before, after)
    chance = sum(math.comb(n, i) for i in range(low + 1)) / 2**n if n else 1
    return "NO_CLEAR_CHANGE" if chance > 0.025 else "REDUCED" if after < before else "INCREASED"


def study(sites: list[tuple], years: dict[int, Counter], early: tuple, late: tuple) -> dict:
    before = {s: sum(years[y][s] for y in early) for s in sites}
    after = {s: sum(years[y][s] for y in late) for s in sites}
    size, had, has = Counter(s[0] for s in sites), defaultdict(int), defaultdict(int)
    for s in sites:
        had[s[0]] += before[s]
        has[s[0]] += after[s]
    result = {r.site_id: r for r in screen([SiteCount(s, s[0], before[s]) for s in sites], 1.0)}
    order = sorted(sites, key=lambda s: (-before[s], s))

    def trend(s):
        return has[s[0]] / had[s[0]]

    def verdict(s) -> str:
        expected, spread = expected_before(result[s], size[s[0]])
        return evaluate(expected, spread, after[s], had[s[0]] - before[s], has[s[0]] - after[s]).verdict

    def verdicts(chosen) -> dict:
        n = len(chosen)
        ours, raw = Counter(map(verdict, chosen)), Counter(naive(before[s], after[s]) for s in chosen)
        return {"sites": n, **{f"{who}_{v.lower()}_pct": round(100 * c[v] / n, 1)
                               for who, c in (("ours", ours), ("naive", raw)) for v in ("REDUCED", "INCREASED")}}

    flagged = {}
    for status in ("PRIORITY", "WATCH", "TYPICAL"):
        group = [s for s in sites if result[s].status == status]
        flagged[status] = {
            "junctions": len(group),
            "share_of_later_crashes_pct": round(100 * sum(after[s] for s in group) / sum(after.values()), 1),
            "later_crashes_vs_average": round(sum(after[s] for s in group)
                                              / sum(has[s[0]] / size[s[0]] for s in group), 2)}
    busy = [s for s in order if before[s] >= 5]
    some = random.Random(1).sample(busy, min(1000, len(busy)))  # noqa: S311  # nosec B311
    return {"before": early, "after": late, "crashes_before": sum(before.values()),
            "crashes_after": sum(after.values()), "flagged": flagged,
            "worst": [{"junctions": n, "happened": sum(after[s] for s in order[:n]),
                       "raw_count_predicts": round(sum(before[s] * trend(s) for s in order[:n])),
                       "we_predict": round(sum(result[s].expected_per_year * trend(s) for s in order[:n]))}
                      for n in (20, 100, 500)],
            "no_known_works": {"worst_100": verdicts(order[:100]), "worst_1000": verdicts(order[:1000]),
                               "random_with_5_or_more": verdicts(some)}}


def main() -> None:
    wanted = sorted({y for pair in PERIODS for part in pair for y in part})
    with ThreadPoolExecutor(8) as pool:
        listed = pool.submit(fetch, "crash_date between '2013-01-01' and '2016-12-31'")
        years = dict(zip(wanted, pool.map(
            lambda y: fetch(f"crash_date between '{y}-01-01' and '{y}-12-31' AND {INJURY}"), wanted), strict=True))
        # Chosen from earlier years, so that being listed does not depend on the test itself.
        sites = sorted(listed.result())
    known = set(sites)
    matched = {y: round(100 * sum(n for s, n in c.items() if s in known) / c.total(), 1)
               for y, c in years.items()}
    if min(matched.values()) < 95:
        raise SystemExit(f"Junction names no longer match: {matched}")
    json.dump({"source": URL, "junctions": len(sites), "matched_pct": matched,
               "studies": [study(sites, years, *p) for p in PERIODS]}, sys.stdout, indent=1)
    print()


if __name__ == "__main__":
    main()
