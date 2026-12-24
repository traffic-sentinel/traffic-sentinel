# Method

Everything here is in `analysis/`, with tests.

## Which sites first? (screening)

Raw crash counts mislead. A site with one bad year tops the list, gets treated,
and "improves" by itself. This is regression to the mean.

We use the **method of moments** from the Highway Safety Manual (1st edition,
section 4.4.2.6). Sites are grouped with similar ones (signals with signals),
and each site is pulled towards its group's average. The noisier the group, the
stronger the pull:

    expected = observed + (mean / variance) × (mean − observed)

| Result | Meaning |
|---|---|
| `PRIORITY` | Above similar sites, with at least 90% probability |
| `WATCH` | Above similar sites, but chance could explain it |
| `TYPICAL` | At or below the group average |
| `NOT_ENOUGH_DATA` | Fewer than 5 sites or 10 crashes in the group, or under a year of data |

The probability comes from the matching gamma-Poisson model. We apply the formula
to crash totals and divide by years afterwards, because the noise assumption
(variance equals mean) holds for counts and not for yearly averages.

**Checked against the manual.** The tests reproduce all 20 published answers in
its worked example (Exhibit 4-53). The variances *printed* in the draft we read
(Exhibit 4-52) do not follow from its own data; recomputing them from the raw
counts does give the published answers.

**Checked on real crashes.** Tested on 118,786 injury crashes in New York, with the
weak points written down: [VALIDATION.md](VALIDATION.md).

**Limits.** The ranking does not account for traffic volume, so a busy junction may rank
high because it is busy. Some regression to the mean can remain. The ranking says
where to look, not why crashes happen.

## Crashes compared with traffic

When a site's traffic has been counted in all 24 hours of the day (at least 30 minutes
in each), the console and the report also show vehicles a day and crashes per million
vehicles. Anything less gives no figure: a morning count is not stretched into a day.
The newest two weeks of each camera are used, and cameras at a site are added together,
so give each counting line its own camera name and do not count a vehicle twice.

This helps to tell a dangerous junction from a busy one. **It does not change the
ranking.** Crashes do not rise in step with traffic, so a rate alone favours busy roads.
Pedestrians are not counted as vehicles.

## Crash clusters

Crashes more than 50 m from any listed site are searched for groups: at least 3
within 75 m. Clusters cannot chain along a road, so each is a place a team can
visit.

## Did it work? (evaluation)

1. Take equal periods before and after the works, one to three years each. The
   works themselves are left out.
2. Start from the *expected* crashes before, not the raw count.
3. Scale by what happened at similar untreated sites, to remove area trends.
4. Compare with the crashes that happened (Hauer, 1997), with a 95% range. The
   range is exact, from the negative binomial distribution. The usual textbook
   formula is too confident when there are few crashes: it can call a fall from
   two crashes to one a success.

It says `REDUCED` only if the whole range is below no change. With small numbers
the usual answer is `NO_CLEAR_CHANGE`, and that is honest.

Two or three years each side work better than one. At the very busiest sites a verdict
is strong evidence, not proof ([VALIDATION.md](VALIDATION.md)).

## Value for money

The benefit-cost ratio uses only costs the council enters. There is no default
cost of a crash: the manual itself advises that these values be endorsed by the
jurisdiction using them.

## Severity

`fatal`, `serious`, `slight`, `damage_only`, for the worst injury in the crash.
KCCA's 2024 report notes that Ugandan police definitions do not fully match WHO's.
Agree the definitions with each council before importing, and do not compare
countries on serious injuries.
