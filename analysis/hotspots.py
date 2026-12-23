"""Find crash clusters where the council has not yet defined a site.

Greedy fixed-radius search: take the crash with the most neighbours, make that a
cluster, remove its members, repeat. Unlike density chaining (DBSCAN), a cluster
can never stretch along a whole road, so each one is a place a team can visit.
"""

from __future__ import annotations

import math
from collections import defaultdict
from dataclasses import dataclass

from .stats import haversine_m


@dataclass(frozen=True)
class Point:
    id: str
    lat: float
    lon: float
    fatal: bool = False


@dataclass(frozen=True)
class Cluster:
    lat: float
    lon: float
    crashes: int
    fatal_crashes: int
    member_ids: tuple[str, ...]


def find_clusters(points: list[Point], radius_m: float = 75, min_crashes: int = 3) -> list[Cluster]:
    if radius_m <= 0 or min_crashes < 2:
        raise ValueError("radius_m must be positive and min_crashes at least 2")
    lat_step = radius_m / 111_000
    max_lat = max((abs(p.lat) for p in points), default=0)
    lon_step = lat_step / max(0.01, math.cos(math.radians(min(max_lat, 89))))
    cells: dict[tuple[int, int], list[int]] = defaultdict(list)
    for i, p in enumerate(points):
        cells[(math.floor(p.lat / lat_step), math.floor(p.lon / lon_step))].append(i)

    near: list[set[int]] = []
    for p in points:
        cy, cx = math.floor(p.lat / lat_step), math.floor(p.lon / lon_step)
        near.append({
            j for dy in (-1, 0, 1) for dx in (-1, 0, 1) for j in cells.get((cy + dy, cx + dx), ())
            if haversine_m(p.lat, p.lon, points[j].lat, points[j].lon) <= radius_m
        })

    free = set(range(len(points)))
    clusters: list[Cluster] = []
    while free:
        best = max(free, key=lambda i: (len(near[i] & free),
                                        sum(points[j].fatal for j in near[i] & free),
                                        points[i].id))
        members = near[best] & free
        if len(members) < min_crashes:
            break
        chosen = [points[j] for j in members]
        clusters.append(Cluster(
            sum(p.lat for p in chosen) / len(chosen), sum(p.lon for p in chosen) / len(chosen),
            len(chosen), sum(p.fatal for p in chosen), tuple(sorted(p.id for p in chosen))))
        free -= members
    return clusters
