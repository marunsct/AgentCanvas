"""N6: the intervals decisions are made on, against known values and a simulation."""

from __future__ import annotations

import math
import random

import pytest

from agentcanvas.services import stats


@pytest.mark.parametrize(
    ("passed", "n", "low", "high"),
    [
        (8, 10, 0.4902, 0.9433),  # Agresti and Coull's textbook case, and R's prop.test(8, 10, correct = FALSE)
        (10, 10, 0.7225, 1.0),
        (0, 20, 0.0, 0.1611),
        (81, 263, 0.2553, 0.3662),  # Newcombe 1998, table I
        (15, 148, 0.0624, 0.1605),
        (1, 29, 0.0061, 0.1718),
    ],
)
def test_wilson_against_published_values(passed, n, low, high):
    found = stats.wilson(passed, n)
    assert found is not None and found == (pytest.approx(low, abs=6e-5), pytest.approx(high, abs=6e-5))


def test_wilson_at_the_edges():
    assert stats.wilson(0, 0) is None
    for minimum in (0.5, 0.6, 0.8, 0.9, 0.95):  # `needed` is the smallest number whose lower bound gets there
        n = stats.needed(minimum)
        assert stats.wilson(n, n)[0] >= minimum - 1e-9 > stats.wilson(n - 1, n - 1)[0]
    assert stats.needed(1.0) is None
    # a mean of scores between 0 and 1 varies no more than passes and failures of the same mean
    assert stats.wilson(7.5, 10) == stats.wilson(0.75 * 10, 10)


def test_kappa_and_its_error():
    table = (20, 5, 10, 15)  # the worked example of most textbooks: agreement 0.7, chance 0.5
    assert stats.kappa(*table) == pytest.approx(0.4)
    # Fleiss, Cohen and Everitt by hand: agreeing cells 0.10972, the others 0.36 * 0.283, less 0.01, over 50 * 0.25
    assert math.sqrt((0.10972 + 0.36 * 0.283 - 0.01) / 12.5) == pytest.approx(0.1270, abs=1e-3)
    assert stats.kappa_error(*table) == pytest.approx(0.1270, abs=5e-5)
    random.seed(7)  # and what 50 runs drawn from those shares really do
    drawn = []
    for _ in range(4000):
        cells = random.choices(range(4), (0.4, 0.1, 0.2, 0.3), k=50)
        drawn.append(stats.kappa(*(cells.count(i) for i in range(4))))
    mean = sum(drawn) / len(drawn)
    assert math.sqrt(sum((k - mean) ** 2 for k in drawn) / len(drawn)) == pytest.approx(0.1270, abs=0.006)
    assert stats.kappa(30, 0, 0, 0) is None and stats.kappa_interval(30, 0, 0, 0) is None  # one verdict only


def test_kappas_interval_holds_the_true_value_about_95_times_in_100():
    random.seed(3)
    for shares, n in (((0.45, 0.05, 0.05, 0.45), 40), ((0.4, 0.1, 0.2, 0.3), 50), ((0.6, 0.1, 0.1, 0.2), 100)):
        true, held = stats.kappa(*shares), 0
        for _ in range(1500):
            cells = random.choices(range(4), shares, k=n)
            found = stats.kappa_interval(*(cells.count(i) for i in range(4)))
            held += found is not None and found[0] <= true <= found[1]
        assert 0.92 <= held / 1500 <= 0.985, (shares, held / 1500)
    # a judge that agreed on all of 20 runs is not certainly perfect
    low, high = stats.kappa_interval(10, 0, 0, 10)
    assert high == 1.0 and 0.6 < low < 0.8
