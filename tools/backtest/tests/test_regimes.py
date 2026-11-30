"""regimes: the per-regime table by hand, the lag, and the three label helpers."""

from __future__ import annotations

import datetime as dt
import math

import numpy as np
import pytest
from backtest import by_regime, calendar_years, date_windows, vol_regimes

R = [0.01, -0.02, 0.03, -0.04, 0.05, -0.06]
AB = ["a", "a", "b", "b", "a", "a"]


def test_by_regime_by_hand() -> None:
    table = by_regime(R, AB, lag=0, periods_per_year=4)
    assert table.columns[:4] == ["regime", "days", "share", "episodes"]
    a, b = table.rows(named=True)
    assert (a["regime"], a["days"], a["share"], a["episodes"]) == ("a", 4, pytest.approx(4 / 6), 2)
    assert (b["regime"], b["days"], b["episodes"]) == ("b", 2, 1)
    assert a["total_return"] == pytest.approx(1.01 * 0.98 * 1.05 * 0.94 - 1)
    days = np.array([0.01, -0.02, 0.05, -0.06])
    assert a["mean_return"] == pytest.approx(days.mean() * 4)
    assert a["vol"] == pytest.approx(days.std(ddof=1) * 2)
    assert a["sharpe"] == pytest.approx(days.mean() / days.std(ddof=1) * 2)
    assert a["worst_day"] == pytest.approx(0.06)
    assert a["worst_drawdown"] == pytest.approx(0.06)  # the two episodes are not joined up
    assert b["worst_drawdown"] == pytest.approx(0.04)
    assert b["worst_day"] == pytest.approx(0.04)
    assert table["note"].to_list() == ["few episodes", "few episodes"]


def test_the_lag_moves_a_label_to_the_next_day() -> None:
    table = by_regime(R, AB)  # the default lag of one day
    a, b = table.rows(named=True)
    assert (a["days"], b["days"]) == (3, 2)  # the first day has no label, the last label is unused
    assert a["total_return"] == pytest.approx(0.98 * 1.03 * 0.94 - 1)
    assert b["total_return"] == pytest.approx(0.96 * 1.05 - 1)
    assert a["share"] == pytest.approx(3 / 5)
    assert by_regime(R, AB, lag=6).height == 0
    assert by_regime(R, AB, lag=9).height == 0


def test_a_label_that_sees_the_day_looks_better_without_the_lag() -> None:
    r = np.random.default_rng(0).normal(0.0, 0.01, 2000)
    told = ["up" if x > 0 else "down" for x in r]  # known only at the close
    cheat = by_regime(r, told, lag=0).rows(named=True)[0]
    fair = {row["regime"]: row for row in by_regime(r, told).rows(named=True)}
    assert cheat["sharpe"] > 15
    assert abs(fair["up"]["sharpe"]) < 2
    assert fair["up"]["note"] == ""  # hundreds of episodes


def test_none_leaves_a_day_out_and_one_day_has_no_vol() -> None:
    table = by_regime(R, ["x", None, None, "y", "y", None], lag=0)
    x, y = table.rows(named=True)
    assert (x["days"], x["share"], x["vol"], x["sharpe"]) == (1, pytest.approx(1 / 3), None, None)
    assert x["worst_day"] == pytest.approx(-0.01)  # its only day is a gain
    assert x["worst_drawdown"] == 0.0
    assert y["days"] == 2
    assert by_regime(R, [None] * 6, lag=0).height == 0
    flat = by_regime([0.01] * 4, ["f"] * 4, lag=0).row(0, named=True)
    assert flat["sharpe"] is None
    for labels, lag in ((AB[:5], 1), (AB, -1)):
        with pytest.raises(ValueError, match="by_regime"):
            by_regime(R, labels, lag=lag)


def test_calendar_years_and_windows() -> None:
    days = [dt.date(2025, 12, 30), dt.date(2025, 12, 31), dt.date(2026, 1, 2), dt.date(2026, 1, 5)]
    assert calendar_years(days) == ["2025", "2025", "2026", "2026"]
    assert calendar_years([dt.datetime(2026, 1, 2, 9)]) == ["2026"]
    spans = {
        "turn": (dt.date(2025, 12, 31), dt.date(2026, 1, 2)),
        "wide": (dt.date(2025, 1, 1), dt.date(2026, 12, 31)),
    }
    assert date_windows(days, spans) == ["wide", "turn", "turn", "wide"]
    assert date_windows(days, {"turn": spans["turn"]}, other="rest") == [
        "rest",
        "turn",
        "turn",
        "rest",
    ]
    table = by_regime([0.01, -0.01, 0.02, 0.03], calendar_years(days), lag=0)
    assert table["regime"].to_list() == ["2025", "2026"]
    assert table["total_return"][1] == pytest.approx(1.02 * 1.03 - 1)


def test_vol_regimes_follow_the_trailing_volatility() -> None:
    rng = np.random.default_rng(1)
    r = np.r_[rng.normal(0, 0.002, 300), rng.normal(0, 0.01, 300), rng.normal(0, 0.03, 300)]
    labels = vol_regimes(r, window=20)
    assert labels[:19] == [None] * 19
    assert labels[19] is not None
    assert set(labels[100:300]) == {"calm"}
    assert labels[400:600].count("normal") > 180  # the cut points fall a few days into a stretch
    assert labels[700:].count("turbulent") > 180
    assert "calm" not in labels[700:]
    counts = [labels.count(name) for name in ("calm", "normal", "turbulent")]
    assert max(counts) - min(counts) <= 2  # three equal groups
    hand = np.std(r[5:25], ddof=1)  # the label of day 24 uses days 5 to 24
    cuts = np.quantile(
        np.lib.stride_tricks.sliding_window_view(r, 20).std(axis=1, ddof=1), (1 / 3, 2 / 3)
    )
    assert labels[24] == ("calm" if hand <= cuts[0] else "normal")
    assert vol_regimes(r, window=20, names=("1", "2", "3"))[-1] == "3"
    table = by_regime(r, labels)
    assert table["vol"].to_list() == sorted(table["vol"].to_list())
    assert math.isclose(table["share"].sum(), 1.0)
    for window in (1, 901):
        with pytest.raises(ValueError, match="window"):
            vol_regimes(r, window=window)


def test_a_constant_regime_has_no_sharpe() -> None:
    for constant in ([0.01] * 10, [0.001] * 252, [0.0001] * 63):
        row = by_regime(constant, ["cash"] * len(constant), lag=0).row(0, named=True)
        assert (row["vol"], row["sharpe"]) == (0.0, None)
    rng = np.random.default_rng(0)
    mixed = np.r_[np.full(30, 0.0001), rng.normal(0.0, 0.01, 30)]
    cash, risk = by_regime(mixed, ["cash"] * 30 + ["risk"] * 30, lag=0).rows(named=True)
    assert cash["sharpe"] is None
    assert risk["sharpe"] is not None


def test_episodes_and_their_drawdowns() -> None:
    joined = by_regime([0.10, -0.05, 0.0, -0.05], ["a", "a", "b", "a"], lag=0).row(0, named=True)
    assert joined["episodes"] == 2  # one day of another regime splits them
    assert joined["worst_drawdown"] == pytest.approx(0.05)  # not 0.0975 across the two
    opening = by_regime([-0.05, 0.01], ["a", "a"], lag=0).row(0, named=True)
    assert opening["worst_drawdown"] == pytest.approx(0.05)  # from the NAV the episode opens at
    five = by_regime([0.01] * 9, ["a", "b"] * 4 + ["a"], lag=0).rows(named=True)
    assert [(row["episodes"], row["note"]) for row in five] == [(5, ""), (4, "few episodes")]


def test_missing_labels_and_bad_windows() -> None:
    nan = float("nan")
    table = by_regime(R, [nan, "a", "a", None, "a", nan], lag=0)
    assert table.select("regime", "days").rows() == [("a", 3)]
    start, end = dt.date(2026, 1, 2), dt.date(2025, 12, 31)
    with pytest.raises(ValueError, match="ends before it starts"):
        date_windows([start], {"back": (start, end)})


def test_vol_regimes_label_every_day_from_its_own_window() -> None:
    r = np.random.default_rng(7).normal(0.0, 0.01, 50)
    trailing = np.array([np.std(r[t - 9 : t + 1], ddof=1) for t in range(9, 50)])
    low, high = np.quantile(trailing, (1 / 3, 2 / 3))
    expected = ["calm" if v <= low else "normal" if v <= high else "turbulent" for v in trailing]
    assert vol_regimes(r, window=10) == [None] * 9 + expected
    flat = vol_regimes(np.r_[np.zeros(60), r], window=10)
    assert flat[9:60] == ["calm"] * 51  # equal volatilities stay in the first group
