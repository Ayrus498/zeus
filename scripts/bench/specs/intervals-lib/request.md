Build a small pure-Python library in ONE file, `src/intervals.py` (standard library only, with type hints; the code of a project goes in `src/`, which is on the import path as `intervals`). An interval is a tuple `(start, end)` of integers with `start <= end`, and covers the numbers from start to end inclusive.

Functions:
- `merge(intervals: list[tuple[int, int]]) -> list[tuple[int, int]]`: merge intervals that overlap or are adjacent integers: `(1, 3)` and `(4, 6)` become `(1, 6)`, but `(1, 3)` and `(5, 6)` stay apart (4 is not covered). The result is sorted by start. The input list is not modified. An empty list gives an empty list.
- `total_length(intervals) -> int`: how many integers the intervals cover altogether (overlaps counted once). `(1, 3)` covers 3 integers.
- `gaps(intervals, lo: int, hi: int) -> list[tuple[int, int]]`: the integer ranges between `lo` and `hi` (inclusive) that no interval covers, sorted.
- `contains(intervals, x: int) -> bool`: whether x is covered.
- Any function raises `ValueError` if an interval has `start > end`; `gaps` raises `ValueError` if `lo > hi`.

Acceptance: all of the above, with the behaviour of the examples.
