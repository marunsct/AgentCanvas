"""Intervals for the numbers decisions are made on (N6): what a few runs can and cannot show.

- `wilson`: a share (pass rate, attacks that held, error rate). Unlike the normal approximation it stays inside 0-1 and
  still says something when every run passed: 10 of 10 is "at least 72%", not "100%, certainly". For scores between 0
  and 1 (a mean of judge scores) it is on the safe side: no such scores vary more than passes and failures with the
  same mean do.
- `kappa_interval`: Cohen's kappa, by its large-sample standard error (Fleiss, Cohen and Everitt 1969), on the table
  with half a run added to every cell: without that, a judge that agreed on all of 20 runs would have no error at all.

Both are 95% intervals. A repeated look (publishing until a gate passes) makes them optimistic: they are honest about
one look at the data."""

from __future__ import annotations

import math

Z = 1.959964  # 95%, two sides


def wilson(passed: float, n: int, z: float = Z) -> tuple[float, float] | None:
    """The interval of a share of `n`; None without data. `passed` may be a sum of scores between 0 and 1."""
    if n <= 0:
        return None
    p = min(1.0, max(0.0, passed / n))
    scale = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / scale
    half = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / scale
    # exact at the ends, where rounding would leave a share of 1 a hair outside its own interval
    return (0.0 if p == 0 else max(0.0, centre - half)), (1.0 if p == 1 else min(1.0, centre + half))


def needed(minimum: float, z: float = Z) -> int | None:
    """How many runs, all passing, it takes for the lower bound to reach `minimum`; None: no number does (1)."""
    if minimum >= 1:
        return None
    return max(1, math.ceil(z * z * minimum / (1 - minimum) - 1e-9))


def kappa(both: float, first: float, second: float, neither: float) -> float | None:
    """Cohen's kappa of two raters: both pass, only the first, only the second, both fail. None: they always gave the
    one verdict."""
    n = both + first + second + neither
    if n <= 0:
        return None
    a, b = (both + first) / n, (both + second) / n
    chance = a * b + (1 - a) * (1 - b)
    return None if chance >= 1 - 1e-12 else ((both + neither) / n - chance) / (1 - chance)


def kappa_error(both: float, first: float, second: float, neither: float) -> float | None:
    """The large-sample standard error of `kappa` (Fleiss, Cohen and Everitt 1969)."""
    k, n = kappa(both, first, second, neither), both + first + second + neither
    if k is None:
        return None
    p11, p10, p01, p00 = both / n, first / n, second / n, neither / n
    a, b = p11 + p10, p11 + p01
    chance = a * b + (1 - a) * (1 - b)
    agree = p11 * (1 - (a + b) * (1 - k)) ** 2 + p00 * (1 - (2 - a - b) * (1 - k)) ** 2
    # a cell's marginals the other way round: the second rater's share of the first's verdict, and the reverse
    differ = (1 - k) ** 2 * (p10 * (b + 1 - a) ** 2 + p01 * ((1 - b) + a) ** 2)
    variance = (agree + differ - (k - chance * (1 - k)) ** 2) / (n * (1 - chance) ** 2)
    return math.sqrt(max(0.0, variance))


def kappa_interval(both: int, first: int, second: int, neither: int, z: float = Z) -> tuple[float, float] | None:
    """The interval of kappa, -1 to 1, always around the estimate; None where kappa is undefined."""
    k = kappa(both, first, second, neither)
    if k is None:
        return None
    cells = (both + 0.5, first + 0.5, second + 0.5, neither + 0.5)
    middle, error = kappa(*cells), kappa_error(*cells)
    assert middle is not None and error is not None
    return max(-1.0, min(k, middle - z * error)), min(1.0, max(k, middle + z * error))


def said(interval: tuple[float, float] | list[float] | None, percent: bool = False) -> str:
    """An interval as the checklists write it."""
    if interval is None:
        return "no interval"
    low, high = interval
    return f"95% interval {low:.0%} to {high:.0%}" if percent else f"95% interval {low:.2f} to {high:.2f}"
