"""Small numerical helpers, so the server does not need SciPy."""

from __future__ import annotations

import math


def gamma_sf(x: float, shape: float, rate: float) -> float:
    """P(X > x) for a gamma distribution (regularised upper incomplete gamma)."""
    if shape <= 0 or rate <= 0:
        raise ValueError("shape and rate must be positive")
    if x <= 0:
        return 1.0
    z = x * rate
    scale = math.exp(-z + shape * math.log(z) - math.lgamma(shape))
    if z < shape + 1:  # series for the lower tail
        term = total = 1.0 / shape
        n = shape
        for _ in range(10_000):
            n += 1
            term *= z / n
            total += term
            if term < total * 1e-14:
                break
        return min(1.0, max(0.0, 1.0 - total * scale))
    # Lentz continued fraction for the upper tail
    tiny = 1e-300
    b = z + 1 - shape
    c = 1 / tiny
    d = 1 / b
    h = d
    for i in range(1, 10_000):
        an = -i * (i - shape)
        b += 2
        d = an * d + b
        d = tiny if abs(d) < tiny else d
        c = b + an / c
        c = tiny if abs(c) < tiny else c
        d = 1 / d
        step = d * c
        h *= step
        if abs(step - 1) < 1e-14:
            break
    return min(1.0, max(0.0, scale * h))


def haversine_m(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    """Great-circle distance in metres."""
    p1, p2 = math.radians(lat1), math.radians(lat2)
    a = (
        math.sin((p2 - p1) / 2) ** 2
        + math.cos(p1) * math.cos(p2) * math.sin(math.radians(lon2 - lon1) / 2) ** 2
    )
    return 2 * 6_371_008.8 * math.asin(min(1.0, math.sqrt(a)))
