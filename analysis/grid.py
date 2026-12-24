"""Find points near a place without measuring the distance to every one."""

from __future__ import annotations

import math
from collections import defaultdict

from .stats import haversine_m


class Grid:
    def __init__(self, points: list[tuple[float, float]], radius_m: float):
        if radius_m <= 0:
            raise ValueError("radius_m must be positive")
        self.points, self.radius = points, radius_m
        # Cells are slightly wider than the radius, so the 3 x 3 block always covers it.
        self.lat_step = 1.01 * radius_m / 111_000
        top = min(max((abs(lat) for lat, _ in points), default=0), 89)
        self.lon_step = self.lat_step / math.cos(math.radians(top))
        self.cells: dict[tuple[int, int], list[int]] = defaultdict(list)
        for i, point in enumerate(points):
            self.cells[self._cell(*point)].append(i)

    def _cell(self, lat: float, lon: float) -> tuple[int, int]:
        return math.floor(lat / self.lat_step), math.floor(lon / self.lon_step)

    def near(self, lat: float, lon: float) -> list[tuple[float, int]]:
        """(distance in metres, index) of every point within the radius."""
        y, x = self._cell(lat, lon)
        found = ((haversine_m(lat, lon, *self.points[i]), i) for dy in (-1, 0, 1) for dx in (-1, 0, 1)
                 for i in self.cells.get((y + dy, x + dx), ()))
        return [(d, i) for d, i in found if d <= self.radius]
