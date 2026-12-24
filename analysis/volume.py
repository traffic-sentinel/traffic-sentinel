"""Vehicles a day from short traffic counts, or no answer when the day is not covered."""

from __future__ import annotations

from datetime import datetime, timedelta

MIN_MINUTES_PER_HOUR = 30


def vehicles_per_day(counts: list[tuple[datetime, float, float]]) -> float | None:
    """Add up the average flow of each hour of the day.

    ``counts`` holds (local start, minutes, vehicles). Every one of the 24 hours needs
    at least 30 counted minutes: a morning count must not be stretched into a whole day.
    """
    vehicles, minutes = [0.0] * 24, [0.0] * 24
    for start, length, seen in counts:
        at, left = start, length
        while left > 1e-9:
            edge = at.replace(minute=0, second=0, microsecond=0) + timedelta(hours=1)
            part = min(left, (edge - at).total_seconds() / 60)
            minutes[at.hour] += part
            vehicles[at.hour] += seen * part / length
            at, left = edge, left - part
    if min(minutes) < MIN_MINUTES_PER_HOUR - 1e-6:
        return None
    return sum(60 * v / m for v, m in zip(vehicles, minutes, strict=True))


def crashes_per_million(crashes: float, daily: float, years: float) -> float | None:
    vehicles = daily * 365.25 * years
    return 1e6 * crashes / vehicles if vehicles > 0 else None
