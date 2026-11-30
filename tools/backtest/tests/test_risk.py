"""risk: the bootstrap's blocks, and VaR, ES and the Sharpe range on series with a known answer."""

from __future__ import annotations

import datetime as dt
import math

import numpy as np
import numpy.typing as npt
import pytest
from backtest import drawdown_risk, drawdowns, shape, sharpe_range, var_es, worst_periods
from backtest.risk import stationary_bootstrap


def test_bootstrap_shape_and_bounds() -> None:
    idx = stationary_bootstrap(50, paths=7, seed=1)
    assert idx.shape == (7, 50)
    assert idx.min() >= 0
    assert idx.max() < 50


def test_bootstrap_block_of_one_never_continues_on_purpose() -> None:
    # block=1 jumps at every step, so consecutive days follow each other only by chance (1/n).
    idx = stationary_bootstrap(1000, paths=20, block=1.0, seed=0)
    follows = (np.diff(idx, axis=1) % 1000 == 1).mean()
    assert follows < 0.01


def test_bootstrap_blocks_average_the_requested_length() -> None:
    idx = stationary_bootstrap(1000, paths=200, block=21.0, seed=0)
    jumps = (np.diff(idx, axis=1) % 1000 != 1).mean()
    assert jumps == pytest.approx(1 / 21, rel=0.05)


def test_bootstrap_wraps_from_the_last_day_to_the_first() -> None:
    idx = stationary_bootstrap(5, paths=1, block=1e9, seed=0)[0]
    assert list(idx) == [(idx[0] + i) % 5 for i in range(5)]


def test_bootstrap_is_reproducible() -> None:
    one, two = (stationary_bootstrap(30, paths=3, seed=4) for _ in range(2))
    assert (one == two).all()


def spaced_losses() -> npt.NDArray[np.float64]:
    """200 days, flat except a loss of 1%..10% every 20th day: ten separate tail events."""
    r = np.zeros(200)
    r[::20] = -np.arange(1, 11) / 100
    return r


def test_var_and_es_by_hand() -> None:
    row = var_es(spaced_losses(), levels=(0.95,), paths=200).row(0, named=True)
    # sorted losses: 190 zeros then 1%..10%; the 95% quantile sits 0.05 of the way from 0 to 1%.
    assert row["var"] == pytest.approx(0.0005)
    assert row["es"] == pytest.approx(0.055)  # mean of 1%..10%
    assert row["events"] == 10
    assert row["note"] == "few tail events, read the range"
    assert row["var_lo"] <= row["var"] <= row["var_hi"]
    assert row["es_lo"] <= row["es"] <= row["es_hi"]


def test_too_few_events_gives_no_figure() -> None:
    row = var_es(spaced_losses(), levels=(0.99,), paths=200).row(0, named=True)
    assert row["events"] == 2  # only the 9% and 10% days are at or beyond the quantile
    assert row["note"] == "not enough data"
    assert row["var"] is None
    assert row["es_hi"] is None
    assert row["normal_var"] is not None


def losses_on(n: int, days: list[int], size: float = 0.01) -> npt.NDArray[np.float64]:
    r = np.zeros(n)
    r[days] = -size
    return r


def test_mostly_flat_run_counts_losing_days_only() -> None:
    # 2000 days, a 3% loss every 40th: the worst 5% is 50 losses and 50 flat days.
    table = var_es(losses_on(2000, list(range(0, 2000, 40)), 0.03), paths=200)
    at95, at975, _ = table.rows(named=True)
    assert at95["es"] == pytest.approx(0.015)
    assert at95["events"] == 50
    assert at95["note"] == ""
    assert at975["es"] == pytest.approx(0.03)
    assert at975["es_lo"] > 0.02  # a resampled history is judged on its own worst 2.5%


@pytest.mark.parametrize(
    ("n", "losses", "note"),
    [
        (100, 4, "not enough data"),
        (100, 5, "few tail events, read the range"),
        (400, 19, "few tail events, read the range"),
        (400, 20, ""),
    ],
)
def test_event_thresholds(n: int, losses: int, note: str) -> None:
    row = var_es(losses_on(n, list(range(0, 20 * losses, 20))), levels=(0.95,), paths=50)
    assert row["events"][0] == losses
    assert row["note"][0] == note


@pytest.mark.parametrize(("gap", "events"), [(5, 1), (6, 5)])
def test_tail_days_more_than_five_apart_are_separate(gap: int, events: int) -> None:
    row = var_es(losses_on(100, [gap * i for i in range(5)]), levels=(0.95,), paths=50)
    assert row["events"][0] == events


def test_adjacent_tail_days_are_one_event() -> None:
    r = np.zeros(200)
    r[100:110] = -np.arange(1, 11) / 100  # the same ten losses, on ten consecutive days
    row = var_es(r, levels=(0.95,), paths=200).row(0, named=True)
    assert row["events"] == 1
    assert row["note"] == "not enough data"


def test_normal_yardstick() -> None:
    r = np.random.default_rng(0).normal(0.0, 0.01, 5000)
    table = var_es(r, paths=300)
    assert table["level"].to_list() == [0.95, 0.975, 0.99]
    row = table.row(0, named=True)
    mu, sd = float(-r.mean()), float(r.std(ddof=1))
    assert row["normal_var"] == pytest.approx(mu + 1.6448536 * sd)
    assert row["normal_es"] == pytest.approx(mu + 2.0627128 * sd)  # pdf(z) / 0.05
    assert row["var"] == pytest.approx(row["normal_var"], rel=0.1)  # normal data: the two agree
    assert row["note"] == ""


def test_sharpe_and_its_range() -> None:
    r = np.random.default_rng(1).normal(0.0005, 0.01, 2000)
    out = sharpe_range(r, paths=500)
    assert out["sharpe"] == pytest.approx(r.mean() / r.std(ddof=1) * math.sqrt(252))
    assert out["lo"] < out["sharpe"] < out["hi"]
    # iid returns: the 90% range is about +/- 1.645 * sqrt(252 / 2000) = +/- 0.58 a year.
    assert out["hi"] - out["lo"] == pytest.approx(2 * 0.58, rel=0.2)


def test_sharpe_range_skips_histories_without_volatility() -> None:
    r = np.zeros(500)
    r[100:103] = [0.01, -0.005, 0.02]  # one three-day trade: many resampled histories are flat
    out = sharpe_range(r, paths=200)
    assert math.isfinite(out["lo"])
    assert math.isfinite(out["hi"])
    assert all(math.isnan(v) for v in sharpe_range(np.zeros(50), paths=20).values())


def test_same_seed_same_range() -> None:
    r = np.random.default_rng(2).normal(0.0, 0.01, 500)
    assert sharpe_range(r, paths=100, seed=3) == sharpe_range(r, paths=100, seed=3)
    assert sharpe_range(r, paths=100, seed=3) != sharpe_range(r, paths=100, seed=4)


@pytest.mark.parametrize("bad", [[0.01], [0.01, math.nan], [[0.01, 0.02]]])
def test_bad_input_raises(bad: npt.ArrayLike) -> None:
    with pytest.raises(ValueError, match="returns must be"):
        var_es(bad)


UP_DOWN = [0.10, -0.10, -0.10, 0.30, -0.05]  # NAV 1.1, 0.99, 0.891, 1.1583, 1.1004


def test_drawdowns_by_hand() -> None:
    first, second = drawdowns(UP_DOWN).rows(named=True)
    assert first == {
        "peak": 0,
        "trough": 2,
        "recovery": 3,
        "depth": pytest.approx(1 - 0.891 / 1.1),
        "days_down": 2,
        "days_to_recover": 1,
    }
    assert second["peak"] == 3
    assert second["depth"] == pytest.approx(0.05)
    assert second["recovery"] is None  # the run ends under water
    assert second["days_to_recover"] is None
    assert drawdowns(UP_DOWN, top=1).height == 1


def test_drawdown_from_the_starting_capital_has_no_peak_day() -> None:
    row = drawdowns([-0.05, 0.10]).row(0, named=True)
    assert row["peak"] is None
    assert (row["trough"], row["recovery"], row["days_down"]) == (0, 1, 1)
    assert row["depth"] == pytest.approx(0.05)


def test_drawdowns_with_dates_and_without_any() -> None:
    days = [dt.date(2026, 1, 5) + dt.timedelta(days=i) for i in range(5)]
    first = drawdowns(UP_DOWN, days).row(0, named=True)
    assert (first["peak"], first["trough"], first["recovery"]) == (days[0], days[2], days[3])
    assert drawdowns(UP_DOWN, days)["recovery"][1] is None
    assert drawdowns([0.01, 0.02]).height == 0


def test_drawdown_risk_realised_figures() -> None:
    out = drawdown_risk(UP_DOWN, paths=50)
    assert out["max_drawdown"] == pytest.approx(0.19)
    assert out["under_water"] == pytest.approx(3 / 5)
    assert 0 <= out["percentile"] <= 1  # type: ignore[operator]
    assert out["planning_p95"] is None  # five days cannot say what a year looks like


def test_planning_drawdown_matches_a_direct_simulation() -> None:
    rng = np.random.default_rng(0)
    out = drawdown_risk(rng.normal(0.0005, 0.01, 5000), paths=1000)
    sim = np.cumprod(1 + rng.normal(0.0, 0.01, (4000, 252)), axis=1)
    sim = np.concatenate([np.ones((4000, 1)), sim], axis=1)
    worst = (1 - sim / np.maximum.accumulate(sim, axis=1)).max(axis=1)
    assert out["planning_median"] == pytest.approx(np.median(worst), rel=0.1)
    assert out["planning_p95"] == pytest.approx(np.quantile(worst, 0.95), rel=0.15)


def test_planning_drawdown_ignores_the_edge() -> None:
    r = np.random.default_rng(3).normal(0.0, 0.01, 1500)
    flat, lucky = drawdown_risk(r, paths=200), drawdown_risk(r + 0.002, paths=200)
    assert lucky["planning_p95"] == pytest.approx(flat["planning_p95"])
    assert lucky["max_drawdown"] < flat["max_drawdown"]  # type: ignore[operator]


def test_drawdowns_are_ordered_by_depth_not_by_date() -> None:
    late = [0.10, -0.05, 0.30, -0.10, -0.10]  # the deeper fall comes second in time
    table = drawdowns(late)
    assert table["depth"].to_list() == pytest.approx([0.19, 0.05])
    assert table["peak"].to_list() == [2, 0]
    assert drawdowns(late, top=1)["peak"].to_list() == [2]


def test_percentile_is_high_when_the_losses_came_together() -> None:
    together, spread = np.full(400, 0.004), np.full(400, 0.004)
    together[200:219] = -0.02
    spread[10::20][:19] = -0.02
    high = drawdown_risk(together, paths=500)["percentile"]
    low = drawdown_risk(spread, paths=500)["percentile"]
    assert high > 0.7 > low  # type: ignore[operator]


def test_planning_drawdown_needs_five_horizons() -> None:
    r = np.random.default_rng(1).normal(0.0, 0.01, 1260)
    assert drawdown_risk(r[:1259], paths=50)["planning_p95"] is None
    assert drawdown_risk(r, paths=50)["planning_p95"] is not None


def _shape(returns: npt.ArrayLike) -> dict[str, tuple[float, str]]:
    return {name: (value, note) for name, value, note in shape(returns).rows()}


def test_shape_of_a_symmetric_series_by_hand() -> None:
    out = _shape([-0.02, -0.01, 0.0, 0.01, 0.02])
    assert out["mean"][0] == pytest.approx(0.0, abs=1e-15)
    assert out["vol"][0] == pytest.approx(math.sqrt(1e-3 / 4))
    assert out["quantile_skew"][0] == pytest.approx(0.0, abs=1e-12)
    assert out["tail_ratio"][0] == pytest.approx(1.0)
    assert out["skew"][0] == pytest.approx(0.0, abs=1e-12)
    assert out["excess_kurtosis"][0] == pytest.approx(1.7 - 3)
    assert out["largest_day_share"] == (
        pytest.approx(0.4),
        "volatility and Sharpe depend on single days",
    )
    assert out["autocorrelation"] == (pytest.approx(0.4), "check for stale prices or look-ahead")


def test_shape_sign_of_the_skews() -> None:
    r = np.random.default_rng(0).exponential(0.01, 4000)  # long right tail
    assert _shape(r)["quantile_skew"][0] > 0.2
    assert _shape(r)["tail_ratio"][0] != _shape(r)["tail_ratio"][0]  # no losing day: no ratio
    assert _shape(r - 0.01)["tail_ratio"][0] > 1.5
    assert _shape(-r)["quantile_skew"][0] < -0.2
    assert _shape(-r)["skew"][0] < -1


def test_shape_flags_a_series_made_by_one_day() -> None:
    r = np.random.default_rng(1).normal(0.0, 0.01, 2000)
    assert [note for _, note in _shape(r).values()] == [""] * 10
    r[700] = -0.60
    out = _shape(r)
    assert out["excess_kurtosis"][1] == "one day sets it, ignore it"
    assert out["largest_day_share"][0] > 0.5
    assert abs(out["quantile_skew"][0]) < 0.1  # the quantile figure does not move


def test_sharpe_without_the_best_days() -> None:
    r = [0.05] * 5 + [-0.001, 0.001] * 10
    out = _shape(r)
    assert out["sharpe"][0] > 5
    assert out["sharpe_ex_best"][0] == pytest.approx(0.0, abs=1e-9)


def test_worst_periods_by_hand() -> None:
    r = [0.10, -0.10, -0.12, 0.30, -0.05]
    table = worst_periods(r, windows=(1, 2, 9))
    assert table.rows() == [
        (1, pytest.approx(0.12), 2, 2),
        (2, pytest.approx(1 - 0.9 * 0.88), 1, 2),
    ]
    days = [dt.date(2026, 1, 5) + dt.timedelta(days=i) for i in range(5)]
    assert worst_periods(r, days, windows=(2,)).row(0)[2:] == (days[1], days[2])
    assert worst_periods([0.01, 0.02], windows=(1,))["loss"][0] == pytest.approx(-0.01)


@pytest.mark.parametrize("n", [10, 252])
def test_shape_of_a_constant_series_is_nan_without_notes(n: int) -> None:
    out = _shape([0.01] * n)
    assert out["mean"][0] == pytest.approx(0.01)
    assert out["vol"] == (0.0, "")
    for name in ("sharpe", "sharpe_ex_best", "skew", "excess_kurtosis", "autocorrelation"):
        assert math.isnan(out[name][0])
        assert out[name][1] == ""


def test_shape_values_by_hand() -> None:
    out = {name: value for name, value, _ in shape([0.01, 0.03], periods_per_year=4).rows()}
    assert out["sharpe"] == pytest.approx(0.02 / math.sqrt(2e-4) * 2)
    assert math.isnan(out["sharpe_ex_best"])
    assert _shape([0.0, 0.0, 1.0])["skew"][0] == pytest.approx(1 / math.sqrt(2))  # population
    assert math.isnan(_shape([0.01, -0.01] * 3)["sharpe_ex_best"][0])  # six days: nothing left
    seven = [0.01, -0.01, 0.02, -0.02, 0.03, -0.03, 0.04]
    assert not math.isnan(_shape(seven)["sharpe_ex_best"][0])
    assert math.isnan(_shape([-0.01, -0.02, -0.03, -0.015])["tail_ratio"][0])  # no winning day


def test_single_day_flags_use_deviations_from_the_mean() -> None:
    r = 0.0002 + np.random.default_rng(2).normal(0.0, 1e-5, 2000)
    r[700] = 0.001  # small beside the sum of squared returns, large beside the volatility
    out = _shape(r)
    assert out["largest_day_share"][1] == "volatility and Sharpe depend on single days"
    assert out["excess_kurtosis"][1] == "one day sets it, ignore it"


def test_shape_thresholds() -> None:
    def flags(big: float) -> tuple[str, str]:
        out = _shape([0.01, 0.01, -0.01, -0.01] * 5 + [big, -big])
        return out["largest_day_share"][1], out["excess_kurtosis"][1]

    assert flags(0.01) == ("", "")  # every day holds 1/22
    assert flags(0.02)[0] != ""  # 4 / 28 of the squares
    assert flags(0.02)[1] == ""  # 16 / 52 of the fourth powers
    alone = _shape([0.01, 0.01, -0.01, -0.01] * 5 + [0.03])  # about 0.8 of the fourth powers
    assert alone["excess_kurtosis"][1] == "one day sets it, ignore it"
    up_down = _shape([0.01, -0.01] * 50)["autocorrelation"]
    assert up_down[0] < -0.9
    assert up_down[1] == "check for stale prices or look-ahead"
    mild = _shape([0.01, 0.01, 0.01, -0.01, -0.01, -0.01] * 20)["autocorrelation"]
    assert 0.1 < mild[0] < 0.4
    assert mild[1] != ""


def test_worst_periods_full_run_and_total_loss() -> None:
    assert worst_periods([0.10, -0.10, -0.12], windows=(3,)).rows() == [
        (3, pytest.approx(1 - 1.1 * 0.9 * 0.88), 0, 2)
    ]
    assert worst_periods([0.1, -1.0, 0.05, -0.2], windows=(1, 2)).rows() == [
        (1, pytest.approx(1.0), 1, 1),
        (2, pytest.approx(1.0), 0, 1),
    ]
