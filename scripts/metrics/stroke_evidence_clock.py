def observed_segments(points, now, first, last, stride=1):
    """Source-index pairs, never across a missing observation or beyond now."""
    if stride < 1:
        raise ValueError("Observation stride must be positive")
    keys = sorted(k for k in points if first <= k <= min(last, now))
    return [(a, b) for a, b in zip(keys, keys[1:]) if b - a == stride]
