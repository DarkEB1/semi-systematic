"""breakdown: the worst days and drawdowns by instrument and cause, and the exposure, by hand."""

from __future__ import annotations

import datetime as dt

import polars as pl
import pytest
from backtest import (
    BpsCost,
    Context,
    Market,
    Result,
    Strategy,
    drawdown_breakdown,
    drawdowns,
    exposure,
    run,
    worst_days,
)

D1, D2, D3, D4 = (dt.date(2026, 3, d) for d in (2, 3, 4, 5))
SPY = {D1: 100.0, D2: 103.0, D3: 101.0, D4: 102.0}
QQQ = {D1: 50.0, D2: 48.0, D3: 51.0, D4: 50.0}


class Fixed(Strategy):
    def __init__(self, plan: dict[dt.date, dict[str, float]]) -> None:
        self.plan = plan

    def on_day(self, ctx: Context) -> dict[str, float] | None:
        return self.plan.get(ctx.date)


def _book(costs: BpsCost | None = None) -> Result:
    """Long 10 SPY and short 5 QQQ from the first close: NAV 1000, 1040, 1005, 1020."""
    market = Market({"SPY": SPY, "QQQ": QQQ})
    plan = {D1: {"SPY": 10.0, "QQQ": -5.0}}
    return (
        run(Fixed(plan), market, capital=1000)
        if costs is None
        else run(Fixed(plan), market, capital=1000, costs=costs)
    )


def test_the_book_is_what_the_other_tests_assume() -> None:
    assert _book().daily["nav"].to_list() == pytest.approx([1000.0, 1040.0, 1005.0, 1020.0])


def test_worst_days_by_hand() -> None:
    table = worst_days(_book(), top=1)
    assert table.columns == ["date", "day_return", "instrument", "price", "cashflow", "cost", "pnl"]
    assert table["date"].to_list() == [D3, D3]
    assert table["day_return"].to_list() == pytest.approx([-35 / 1040] * 2)
    assert table["instrument"].to_list() == ["SPY", "QQQ"]  # the larger loser first
    assert table["price"].to_list() == pytest.approx([-20 / 1040, -15 / 1040])
    assert table["pnl"].sum() == pytest.approx(-35 / 1040)


def test_worst_days_order_and_costs() -> None:
    res = _book(BpsCost(10))
    table = worst_days(res, top=3)
    days = table["date"].unique(maintain_order=True).to_list()
    assert days == [D3, D1, D4]  # the first day loses the trading cost
    first = table.filter(pl.col("date") == D1)
    assert first["cost"].to_list() == pytest.approx(
        [-1.0 / 1000, -0.25 / 1000]
    )  # 10 bp of 1000, 250
    assert first["price"].to_list() == [0.0, 0.0]
    per_day = table.group_by("date").agg(pl.col("pnl").sum(), pl.col("day_return").first())
    assert per_day["pnl"].to_list() == pytest.approx(per_day["day_return"].to_list())
    assert worst_days(res, top=10)["date"].n_unique() == 4


def test_drawdown_breakdown_by_hand() -> None:
    res = _book()
    table = drawdown_breakdown(res)
    assert table.columns[:5] == ["rank", "peak", "trough", "depth", "instrument"]
    assert table.select("rank", "peak", "trough", "instrument").rows() == [
        (1, D2, D3, "SPY"),
        (1, D2, D3, "QQQ"),
    ]
    assert table["depth"].to_list() == pytest.approx([35 / 1040] * 2)
    assert table["pnl"].to_list() == pytest.approx([-20 / 1040, -15 / 1040])
    assert drawdowns(res.returns.to_numpy())["depth"][0] == pytest.approx(-table["pnl"].sum())


def test_drawdown_from_the_starting_capital_and_over_several_days() -> None:
    market = Market({"SPY": {D1: 100.0, D2: 98.0, D3: 95.0, D4: 99.0}, "QQQ": QQQ})
    res = run(Fixed({D1: {"SPY": 10.0, "QQQ": 2.0}}), market, capital=1000, costs=BpsCost(10))
    table = drawdown_breakdown(res, top=1)
    assert table["peak"].to_list() == [None, None]  # under water from the first cost
    assert table["trough"].to_list() == [D3, D3]
    spy = table.row(0, named=True)
    assert spy["instrument"] == "SPY"
    assert spy["price"] == pytest.approx(-50 / 1000)  # two days of falls
    assert spy["cost"] == pytest.approx(-1.0 / 1000)
    assert table["pnl"].sum() == pytest.approx(-table["depth"][0])
    flat = run(Fixed({}), market, capital=1000)
    assert drawdown_breakdown(flat).height == 0
    assert drawdown_breakdown(flat).columns == table.columns


def test_exposure_by_hand() -> None:
    out = exposure(_book())
    gross = [1250 / 1000, 1270 / 1040, 1265 / 1005, 1270 / 1020]
    net = [750 / 1000, 790 / 1040, 755 / 1005, 770 / 1020]
    assert out["mean_gross"] == pytest.approx(sum(gross) / 4)
    assert out["max_gross"] == pytest.approx(max(gross))
    assert (out["mean_net"], out["min_net"], out["max_net"]) == (
        pytest.approx(sum(net) / 4),
        pytest.approx(min(net)),
        pytest.approx(max(net)),
    )
    assert out["time_in_market"] == 1.0
    assert (out["largest_long"], out["largest_long_instrument"], out["largest_long_date"]) == (
        pytest.approx(1010 / 1005),
        "SPY",
        D3,
    )
    assert (out["largest_short"], out["largest_short_instrument"], out["largest_short_date"]) == (
        pytest.approx(255 / 1005),
        "QQQ",
        D3,
    )
    assert (out["top_instrument"], out["top_share"]) == ("SPY", pytest.approx(20 / 20))


def test_exposure_of_a_late_and_an_empty_book() -> None:
    market = Market({"SPY": SPY, "QQQ": QQQ})
    late = exposure(run(Fixed({D3: {"SPY": 5.0, "QQQ": 4.0}}), market, capital=1000))
    assert late["time_in_market"] == 0.5
    assert late["largest_short"] is None
    assert late["largest_short_instrument"] is None
    assert (late["top_instrument"], late["top_share"]) == ("SPY", pytest.approx(5 / 9))
    empty = exposure(run(Fixed({}), market, capital=1000))
    assert (empty["mean_gross"], empty["time_in_market"]) == (0.0, 0.0)
    assert (empty["largest_long"], empty["top_instrument"], empty["top_share"]) == (
        None,
        None,
        None,
    )
