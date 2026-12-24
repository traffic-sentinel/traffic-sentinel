"""Find crash clusters where the council has not yet defined a site.

Greedy fixed-radius search: take the crash with the most neighbours, make that a
cluster, remove its members, repeat. Unlike density chaining (DBSCAN), a cluster
can never stretch along a whole road, so each one is a place a team can visit.
"""

from __future__ import annotations

import heapq
from dataclasses import dataclass

from .grid import Grid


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
    points = sorted(points, key=lambda p: p.id, reverse=True)  # settles ties
    grid = Grid([(p.lat, p.lon) for p in points], radius_m)
    near = [{j for _, j in grid.near(p.lat, p.lon)} for p in points]
    free = set(range(len(points)))

    def rank(i: int) -> tuple[int, int, int]:
        members = near[i] & free
        return -len(members), -sum(points[j].fatal for j in members), i

    # Ranks only get worse as crashes are taken, so one that is still current is the best left.
    queue = [rank(i) for i in free]
    heapq.heapify(queue)
    clusters: list[Cluster] = []
    while queue:
        old = heapq.heappop(queue)
        best = old[2]
        if best not in free:
            continue
        now = rank(best)
        if -now[0] < min_crashes:
            continue
        if now != old:
            heapq.heappush(queue, now)
            continue
        members = near[best] & free
        chosen = [points[j] for j in members]
        clusters.append(Cluster(
            sum(p.lat for p in chosen) / len(chosen), sum(p.lon for p in chosen) / len(chosen),
            len(chosen), sum(p.fatal for p in chosen), tuple(sorted(p.id for p in chosen))))
        free -= members
    return clusters
