"""The screening maths is checked against the Highway Safety Manual's own example."""

import math
import random
from datetime import datetime, timedelta
from statistics import fmean, variance

import pytest

from analysis.evaluation import benefit_cost_ratio, evaluate, present_value
from analysis.grid import Grid
from analysis.hotspots import Point, find_clusters
from analysis.screening import SiteCount, adjust, epdo_score, screen
from analysis.stats import gamma_sf, haversine_m, nb_cdf
from analysis.volume import crashes_per_million, vehicles_per_day

# HSM Exhibits 4-50, 4-51 and 4-53: site -> (observed crashes/year, published adjusted value).
# The variances printed in Exhibit 4-52 (10.5 and 18.8) do not follow from these
# observations; recomputing them gives about 13.8 and 10.4, and those do reproduce
# the published answers. So the test derives the variance from the raw data.
TWSC = {2: (11.7, 8.6), 3: (7.7, 7.3), 7: (11.3, 8.5), 10: (5.7, 6.7), 15: (5.7, 6.7),
        17: (4.3, 6.3), 19: (3.7, 6.0)}
SIGNAL = {1: (7.3, 6.8), 4: (4.3, 5.1), 5: (5.0, 5.5), 6: (3.0, 4.4), 8: (3.0, 4.4),
          9: (12.3, 9.6), 11: (12.7, 9.8), 12: (10.7, 8.6), 13: (2.0, 3.8), 14: (3.3, 4.6),
          16: (7.0, 6.6), 18: (6.3, 6.2), 20: (2.7, 4.2)}


@pytest.mark.parametrize("group", [TWSC, SIGNAL], ids=["twsc", "signal"])
def test_adjustment_matches_the_manual(group):
    observed = [o for o, _ in group.values()]
    mean, var = fmean(observed), variance(observed)
    for site, (value, published) in group.items():
        assert adjust(value, mean, var) == pytest.approx(published, abs=0.15), site


def test_epdo_matches_the_manual():
    costs = {"fatal": 4_008_900, "injury": 82_600, "damage_only": 7_400}
    score = epdo_score({"fatal": 1, "injury": 17, "damage_only": 16}, costs)
    assert score == pytest.approx(745, abs=5)  # manual rounds the weights first
    with pytest.raises(ValueError):
        epdo_score({"fatal": 1}, {"damage_only": 1})


def _sites(counts, group="signal"):
    return [SiteCount(f"s{i}", group, c) for i, c in enumerate(counts)]


def test_screen_flags_the_outlier_and_shrinks_it():
    result = screen(_sites([2, 3, 1, 2, 4, 2, 3, 30]), years=3)
    top = result[0]
    assert (top.site_id, top.status) == ("s7", "PRIORITY")
    assert top.expected_per_year < top.observed_per_year
    assert top.probability_above_group > 0.99


def test_screen_does_not_invent_priorities_from_noise():
    result = screen(_sites([5, 4, 6, 5, 5, 4, 6]), years=3)
    assert {s.status for s in result} == {"TYPICAL"}


def test_screen_refuses_thin_data():
    assert {s.status for s in screen(_sites([9, 0, 1]), 3)} == {"NOT_ENOUGH_DATA"}
    assert {s.status for s in screen(_sites([1, 0, 1, 0, 0, 0]), 3)} == {"NOT_ENOUGH_DATA"}
    with pytest.raises(ValueError):
        screen(_sites([1]), 0)


def test_groups_are_compared_only_with_themselves():
    busy = _sites([20, 22, 19, 21, 20], "highway")
    quiet = [SiteCount(f"q{i}", "local", c) for i, c in enumerate([1, 2, 1, 2, 14])]
    result = {s.site_id: s for s in screen(busy + quiet, 3)}
    assert result["q4"].status == "PRIORITY"
    assert result["s1"].status == "TYPICAL"


def test_gamma_sf_known_values():
    assert gamma_sf(2, 1, 1) == pytest.approx(math.exp(-2))
    assert gamma_sf(0.5, 1, 3) == pytest.approx(math.exp(-1.5))
    assert gamma_sf(4, 3, 1) == pytest.approx(math.exp(-4) * (1 + 4 + 8))
    assert gamma_sf(0, 2, 2) == 1


def test_evaluation_verdicts():
    assert evaluate(40, 30, 8, 200, 200).verdict == "REDUCED"
    assert evaluate(10, 8, 40, 200, 200).verdict == "INCREASED"
    assert evaluate(6, 5, 4, 200, 200).verdict == "NO_CLEAR_CHANGE"
    assert evaluate(6, 5, 1, 4, 200).verdict == "NOT_ENOUGH_DATA"
    assert evaluate(0, 0, 1, 50, 50).verdict == "NOT_ENOUGH_DATA"


def test_evaluation_removes_the_area_trend():
    # Crashes halved at the site, but they halved everywhere else too.
    result = evaluate(40, 30, 20, 400, 200)
    assert result.verdict == "NO_CLEAR_CHANGE"
    assert result.crash_factor == pytest.approx(1, abs=0.1)


def test_zero_crashes_after_a_quiet_start_is_not_proof():
    assert evaluate(1.5, 1.2, 0, 100, 100).verdict == "NO_CLEAR_CHANGE"


def test_two_crashes_down_to_one_is_not_proof():
    assert evaluate(4.3, 2.5, 1, 100, 100).verdict == "NO_CLEAR_CHANGE"


@pytest.mark.parametrize("expected", [1, 2, 4, 8, 20, 60])
def test_false_alarms_are_rare_even_with_few_crashes(expected):
    """If the works did nothing, each wrong verdict must have at most a 2.5% chance."""
    variance, shape = 0.1 * expected**2, 1 / (0.1 + 2 / 200)
    wrong = {"REDUCED": 0.0, "INCREASED": 0.0, "NO_CLEAR_CHANGE": 0.0}
    for n in range(expected * 8 + 20):
        chance = nb_cdf(n, expected, shape) - nb_cdf(n - 1, expected, shape)
        wrong[evaluate(expected, variance, n, 200, 200).verdict] += chance
    assert wrong["REDUCED"] <= 0.025 and wrong["INCREASED"] <= 0.025


def test_nb_cdf_known_values():
    assert nb_cdf(0, 1, 1) == pytest.approx(0.5)
    assert nb_cdf(1, 1, 1) == pytest.approx(0.75)
    assert nb_cdf(1, 4, 1e9) == pytest.approx(5 * math.exp(-4), rel=1e-6)  # plain Poisson
    assert nb_cdf(900, 1000, 1e9) == pytest.approx(0.00073, abs=2e-4)  # large counts do not underflow
    assert nb_cdf(-1, 3, 2) == 0 and nb_cdf(3, 0, 2) == 1


def test_economics():
    assert present_value(100, 10, 0) == 1000
    assert present_value(100, 1, 0.1) == pytest.approx(90.909, abs=1e-3)
    assert benefit_cost_ratio(10, 0.8, 50, 100, 0, 10, 0) == pytest.approx(10)
    with pytest.raises(ValueError):
        benefit_cost_ratio(1, 1, 1, 0, 0, 1, 0)


def test_clusters_are_compact_and_do_not_chain():
    line = [Point(f"p{i:02}", 0.3 + i * 0.0004, 32.58) for i in range(20)]  # 44 m apart
    clusters = find_clusters(line, radius_m=75)
    assert len(clusters) > 1
    for c in clusters:
        assert c.crashes <= 3
    ids = [m for c in clusters for m in c.member_ids]
    assert len(ids) == len(set(ids))
    assert find_clusters([]) == []


def test_haversine():
    assert haversine_m(0, 0, 0, 1) == pytest.approx(111_195, rel=1e-3)


@pytest.mark.parametrize("lat", [0.31, -4.3, 40.85])
def test_grid_finds_the_same_points_as_measuring_every_distance(lat):
    rng = random.Random(3)
    points = [(lat + rng.uniform(-.004, .004), 32.58 + rng.uniform(-.004, .004)) for _ in range(400)]
    grid = Grid(points, 50)
    for here in points[:100] + [(lat + .0041, 32.5841), (lat - .0041, 32.5759)]:
        slow = sorted((d, i) for i, p in enumerate(points) if (d := haversine_m(*here, *p)) <= 50)
        assert sorted(grid.near(*here)) == slow


def test_vehicles_per_day_needs_the_whole_day():
    day = datetime(2026, 12, 1)
    hourly = [(day + timedelta(hours=h), 60, 10 * h) for h in range(24)]
    assert vehicles_per_day(hourly) == pytest.approx(sum(10 * h for h in range(24)))
    assert vehicles_per_day(hourly * 2) == pytest.approx(2760)  # a second day is averaged, not added
    assert vehicles_per_day(hourly[:-1]) is None and vehicles_per_day([]) is None
    assert vehicles_per_day([(day + timedelta(hours=7, minutes=20), 1440, 5000)]) == pytest.approx(5000)
    assert vehicles_per_day([(t, 15, n / 4) for t, _, n in hourly]) is None
    assert crashes_per_million(10, 1e6 / 365.25, 2) == pytest.approx(5)
    assert crashes_per_million(10, 0, 2) is None
