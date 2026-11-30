"""variants: runs under different assumptions side by side, and the break-even cost multiple."""

from __future__ import annotations

import datetime as dt

import numpy as np
import pytest
from backtest import (
    BpsCost,
    Context,
    Market,
    Result,
    Strategy,
    break_even_cost,
    compare,
    metrics,
    run,
)

DAYS = [dt.date(2026, 1, 5) + dt.timedelta(days=i) for i in range(300)]


class Flip(Strategy):
    """Ten units on even days, twenty on odd ones: it trades every day, whatever its NAV."""

    def on_day(self, ctx: Context) -> dict[str, float] | None:
        return {"XYZ": 10.0 if DAYS.index(ctx.date) % 2 == 0 else 20.0}


def _market(drift: float = 0.002, seed: int = 0) -> Market:
    steps = np.random.default_rng(seed).normal(drift, 0.01, len(DAYS))
    return Market({"XYZ": dict(zip(DAYS, (100 * np.cumprod(1 + steps)).tolist(), strict=True))})


def _run(bps: float, *, delay: int = 0, drift: float = 0.002) -> Result:
    return run(Flip(), _market(drift), capital=10_000, costs=BpsCost(bps), delay=delay)


def test_compare_by_hand() -> None:
    runs = {"base": _run(5), "costs x3": _run(15), "next close": _run(5, delay=1)}
    table = compare(runs)
    assert table["variant"].to_list() == ["base", "costs x3", "next close"]
    assert table.columns[-2:] == ["return_change", "sharpe_change"]
    for name, res in runs.items():
        row = table.row(table["variant"].to_list().index(name), named=True)
        m = metrics(res)
        assert row["sharpe"] == pytest.approx(m["sharpe"])
        assert row["max_drawdown"] == pytest.approx(m["max_drawdown"])
        assert row["sharpe_change"] == pytest.approx(m["sharpe"] - metrics(runs["base"])["sharpe"])
    assert table["sharpe_change"][0] == 0.0
    assert table["return_change"][1] < 0  # dearer trading costs return
    assert table["cost_drag"][1] == pytest.approx(
        3 * table["cost_drag"][0], rel=0.03
    )  # per mean NAV


def test_compare_base_and_year_length() -> None:
    runs = {"a": _run(5), "b": _run(15)}
    against_b = compare(runs, base="b")
    assert against_b["sharpe_change"].to_list() == pytest.approx(
        [-compare(runs)["sharpe_change"][1], 0.0]
    )
    assert compare(runs, periods_per_year=260)["sharpe"][0] == pytest.approx(
        metrics(runs["a"], periods_per_year=260)["sharpe"]
    )
    with pytest.raises(ValueError, match="no results"):
        compare({})
    with pytest.raises(ValueError, match="base"):
        compare(runs, base="c")


def test_break_even_cost_is_where_a_rerun_ends_flat() -> None:
    res = _run(5)
    out = break_even_cost(res, paths=200)
    daily = res.daily
    assert out["multiple"] == pytest.approx(
        (daily["pnl"].sum() + daily["cost"].sum()) / daily["cost"].sum()
    )
    assert out["multiple"] > 1  # type: ignore[operator]
    assert out["lo"] < out["multiple"] < out["hi"]  # type: ignore[operator]
    assert out["note"] == ""
    flat = _run(5 * out["multiple"])  # type: ignore[operator]
    assert flat.daily["pnl"].sum() == pytest.approx(0.0, abs=1e-6 * daily["cost"].sum())
    assert break_even_cost(res, paths=200) == out
    assert break_even_cost(res, paths=200, seed=1)["lo"] != out["lo"]


def test_break_even_cost_of_a_losing_and_of_a_free_run() -> None:
    losing = break_even_cost(_run(5, drift=-0.004), paths=50)
    assert losing["multiple"] < 0  # type: ignore[operator]
    assert losing["note"] == "the run loses before costs"
    free = break_even_cost(run(Flip(), _market(), capital=10_000), paths=50)
    assert (free["multiple"], free["lo"], free["note"]) == (None, None, "the run paid no costs")


def test_break_even_cost_without_a_range() -> None:
    class Once(Strategy):
        def on_day(self, ctx: Context) -> dict[str, float] | None:
            return {"XYZ": 10.0} if ctx.date == DAYS[0] else None

    out = break_even_cost(run(Once(), _market(), capital=10_000, costs=BpsCost(5)), paths=100)
    assert out["multiple"] is not None  # one costly day in three hundred
    assert (out["lo"], out["hi"]) == (None, None)
    assert out["note"] == "too few costly days: no range"


def test_compare_keeps_the_order_and_every_figure() -> None:
    runs = {"z later": _run(15), "a base": _run(5)}
    table = compare(runs, base="a base")
    assert table["variant"].to_list() == ["z later", "a base"]
    late, base = metrics(runs["z later"]), metrics(runs["a base"])
    row = table.row(0, named=True)
    for key in ("total_return", "ann_return", "ann_vol", "turnover", "cost_drag"):
        assert row[key] == pytest.approx(late[key])
    assert row["return_change"] == pytest.approx(late["ann_return"] - base["ann_return"])


def test_break_even_range_and_notes() -> None:
    res = _run(5)
    cost = res.daily["cost"].to_numpy()
    gross = res.daily["pnl"].to_numpy() + cost
    from backtest.risk import stationary_bootstrap

    idx = stationary_bootstrap(cost.size, paths=300, block=5.0, seed=3)
    draws = gross[idx].sum(axis=1) / cost[idx].sum(axis=1)
    out = break_even_cost(res, paths=300, block=5.0, seed=3)
    assert (out["lo"], out["hi"]) == pytest.approx(tuple(np.quantile(draws, (0.05, 0.95))))

    class Monthly(Strategy):
        def on_day(self, ctx: Context) -> dict[str, float] | None:
            i = DAYS.index(ctx.date)
            return {"XYZ": 10.0 + i // 30} if i % 30 == 0 else None

    few = break_even_cost(run(Monthly(), _market(), capital=10_000, costs=BpsCost(5)), paths=100)
    assert few["lo"] is not None
    assert few["note"] == "few costly days"  # ten days with a cost
    losing = break_even_cost(
        run(Monthly(), _market(-0.004), capital=10_000, costs=BpsCost(5)), paths=100
    )
    assert losing["note"] == "the run loses before costs; few costly days"
