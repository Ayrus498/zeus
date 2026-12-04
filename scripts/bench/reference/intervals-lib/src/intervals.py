"""Reference solution."""
Interval = tuple[int, int]


def _check(intervals: list[Interval]) -> None:
    for s, e in intervals:
        if s > e:
            raise ValueError(f"bad interval {(s, e)}")


def merge(intervals: list[Interval]) -> list[Interval]:
    _check(intervals)
    out: list[Interval] = []
    for s, e in sorted(intervals):
        if out and s <= out[-1][1] + 1:
            out[-1] = (out[-1][0], max(out[-1][1], e))
        else:
            out.append((s, e))
    return out


def total_length(intervals: list[Interval]) -> int:
    return sum(e - s + 1 for s, e in merge(intervals))


def gaps(intervals: list[Interval], lo: int, hi: int) -> list[Interval]:
    if lo > hi:
        raise ValueError("lo > hi")
    out, cur = [], lo
    for s, e in merge(intervals):
        if e < lo or s > hi:
            continue
        if s > cur:
            out.append((cur, s - 1))
        cur = max(cur, e + 1)
    if cur <= hi:
        out.append((cur, hi))
    return out


def contains(intervals: list[Interval], x: int) -> bool:
    _check(intervals)
    return any(s <= x <= e for s, e in intervals)
