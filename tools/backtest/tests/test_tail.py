"""tail: the generalised Pareto fit on samples with a known shape."""

from __future__ import annotations

import math

import numpy as np
import pytest
from backtest import gpd_fit, tail_fit, tail_thresholds
from backtest.tail import _nll
from scipy.stats import genpareto

AT_LIMIT = "the fit ran to its limit (losses capped or tied, or too few tail days): no figure"


def _pareto_losses(xi: float, n: int, seed: int) -> np.ndarray:
    """Returns whose losses are exactly Pareto with tail shape xi (every excess is then GPD)."""
    return -0.001 * (1 + np.random.default_rng(seed).pareto(1 / xi, n))


@pytest.mark.parametrize(("xi", "beta"), [(0.3, 0.01), (0.0, 0.02), (-0.2, 0.01)])
def test_gpd_fit_recovers_known_parameters(xi: float, beta: float) -> None:
    x = genpareto.rvs(xi, scale=beta, size=20000, random_state=1)
    got_xi, got_beta = gpd_fit(x)
    assert got_xi == pytest.approx(xi, abs=0.03)
    assert got_beta == pytest.approx(beta, rel=0.05)


@pytest.mark.parametrize(
    ("xi", "size", "seed"), [(0.25, 400, 3), (0.0, 100, 100078), (-0.3, 60, 5), (0.6, 30, 11)]
)
def test_gpd_fit_agrees_with_scipy(xi: float, size: int, seed: int) -> None:
    # (0.0, 100, 100078) is a sample whose moment start puts the largest excess out of reach
    x = genpareto.rvs(xi, scale=0.01, size=size, random_state=seed)
    ref_xi, _, ref_beta = genpareto.fit(x, floc=0)
    got_xi, got_beta = gpd_fit(x)
    assert got_xi == pytest.approx(ref_xi, abs=5e-3)
    assert got_beta == pytest.approx(ref_beta, rel=5e-3)


def test_gpd_fit_stops_at_the_floor_on_a_ceiling() -> None:
    assert gpd_fit([0.01] * 10)[0] == pytest.approx(-0.5, abs=1e-3)


def test_gpd_fit_refuses_bad_input() -> None:
    for bad in ([0.01], [0.0, 0.0], [0.01, -0.01], [0.01, float("nan")]):
        with pytest.raises(ValueError, match="gpd_fit"):
            gpd_fit(bad)


def test_likelihood_by_hand() -> None:
    x = np.array([0.01, 0.02, 0.04])
    assert _nll(0.5, 0.02, x) == pytest.approx(3 * math.log(0.02) + 3 * math.log(1.25 * 1.5 * 2))
    assert _nll(0.0, 0.02, x) == pytest.approx(3 * math.log(0.02) + 3.5)  # the exponential limit
    assert _nll(1e-6, 0.02, x) == pytest.approx(_nll(0.0, 0.02, x), abs=1e-4)
    assert _nll(-0.4, 0.015, x) == math.inf  # an excess of 0.04 is beyond 0.015 / 0.4
    assert _nll(-0.4, 0.017, x) < math.inf
    assert _nll(-0.6, 1.0, x) == math.inf  # under the floor
    assert _nll(2.5, 1.0, x) == math.inf
    assert _nll(0.5, 0.0, x) == math.inf


def test_tail_fit_on_a_pareto_tail() -> None:
    out = tail_fit(_pareto_losses(0.3, 5000, 0), paths=200)
    assert out["exceedances"] == 500
    assert out["xi"] == pytest.approx(0.3, abs=0.1)
    assert out["hill"] == pytest.approx(0.3, abs=0.06)
    assert out["xi_lo"] < 0.3 < out["xi_hi"]  # type: ignore[operator]
    assert out["xi_lo"] < out["xi"] < out["xi_hi"]  # type: ignore[operator]
    assert out["note"] == ""
    assert tail_fit(_pareto_losses(0.3, 5000, 0), paths=200) == out  # the seed fixes the range


def test_tail_fit_tells_a_thin_tail_from_a_heavy_one() -> None:
    rng = np.random.default_rng(5)
    thin = tail_fit(rng.normal(0.0, 0.01, 5000), paths=50)
    heavy = tail_fit(0.01 * rng.standard_t(3, 5000), paths=50)
    assert thin["xi"] < 0.1 < heavy["xi"]  # type: ignore[operator]


def test_tail_fit_on_normal_returns_agrees_with_scipy() -> None:
    # a sample on which the search used to return its starting point
    r = np.random.default_rng(259).normal(0.0, 0.01, 1000)
    loss = np.sort(-r)
    ref = genpareto.fit(loss[-100:] - loss[-101], floc=0)[0]
    assert tail_fit(r, paths=2)["xi"] == pytest.approx(ref, abs=5e-3)


LOSSES = [0.03, 0.035, 0.04, 0.05, 0.07, 0.12]


def _spread(losses: list[float], threshold_day: int) -> np.ndarray:
    """Sixty winning days with ``losses`` ten days apart and a 2% loss on ``threshold_day``."""
    r = np.full(60, 0.01)
    r[np.arange(len(losses)) * 10] = [-x for x in losses]
    r[threshold_day] = -0.02
    return r


def test_tail_fit_by_hand() -> None:
    out = tail_fit(_spread(LOSSES, 57), paths=20)  # the threshold day is not a fitted day
    assert out["threshold"] == pytest.approx(0.02)
    assert (out["exceedances"], out["events"]) == (6, 6)
    assert out["hill"] == pytest.approx(np.mean([math.log(x / 0.02) for x in LOSSES]))
    assert "few tail events, read the range" in str(out["note"])


def test_tail_fit_needs_five_events() -> None:
    r = np.full(40, 0.01)
    r[[3, 4, 20, 30]] = [-0.02, -0.05, -0.03, -0.04]
    out = tail_fit(r, share=0.075, paths=10)  # the worst three days: 4, 30 and 20
    assert out["threshold"] == pytest.approx(0.02)
    assert (out["exceedances"], out["events"]) == (3, 3)
    assert (out["xi"], out["note"]) == (None, "not enough data")


@pytest.mark.parametrize(
    "returns",
    [
        np.linspace(0.001, 0.02, 100),  # no losing day
        np.r_[np.zeros(85), np.full(15, -0.01)],  # the threshold is among the equal worst days
        np.r_[np.zeros(95), -np.linspace(0.01, 0.05, 5)],  # the threshold is a flat day
    ],
)
def test_tail_fit_without_a_tail(returns: np.ndarray) -> None:
    out = tail_fit(returns, paths=10)
    assert (out["threshold"], out["xi"], out["note"]) == (None, None, "not enough data")


def test_tail_fit_gives_no_figure_at_a_limit() -> None:
    stopped = np.full(200, 0.001)
    stopped[::10] = -0.02  # a stop-loss: every bad day is the same
    stopped[5] = -0.005
    out = tail_fit(stopped, paths=10)
    assert (out["events"], out["xi"], out["hill"], out["note"]) == (20, None, None, AT_LIMIT)
    floored = np.maximum(np.random.default_rng(6).normal(0.0003, 0.01, 2000), -0.02)
    assert tail_fit(floored, share=0.03, paths=10)["note"] == AT_LIMIT


def test_tail_fit_gives_no_figure_when_fitted_days_tie_with_the_threshold() -> None:
    r = np.full(200, 0.001)
    r[::8] = -0.02  # a 2% stop-loss that four days gap through
    r[[0, 48, 96, 144]] = [-0.03, -0.025, -0.04, -0.022]
    out = tail_fit(r, paths=10)
    assert (out["xi"], out["beta"], out["note"]) == (None, None, AT_LIMIT)
    table = tail_thresholds(r, counts=(10, 20))
    assert table["xi"].to_list() == [None, None]
    assert table["note"].to_list() == [AT_LIMIT, AT_LIMIT]
    assert gpd_fit([0.0, 0.01])[0] == pytest.approx(2.0, abs=1e-3)  # at the limit: not a fit


def test_tail_fit_gives_no_figure_with_a_minority_of_tied_days() -> None:
    r = np.full(200, 0.001)
    r[::8] = -0.02  # 25 days at a 2% stop
    gaps = -0.01 * np.log(1 - (np.arange(16) + 0.5) / 16)  # 16 of them gap through
    r[np.arange(0, 128, 8)] = -0.02 - gaps
    out = tail_fit(r, paths=10)  # 20 fitted days, 4 of them at the stop
    assert (out["xi"], out["note"]) == (None, AT_LIMIT)
    table = tail_thresholds(r, counts=(16, 20))
    assert table["xi"][0] == pytest.approx(gpd_fit(gaps)[0])  # no tied day among the worst 16
    assert (table["xi"][1], table["note"][1]) == (None, AT_LIMIT)
    rounded = np.round(np.random.default_rng(1026).normal(0.0, 0.01, 5000), 3)
    assert tail_fit(rounded, paths=10)["note"] == AT_LIMIT


def test_tied_days_are_found_when_the_stop_is_computed_from_prices() -> None:
    rng = np.random.default_rng(2)
    r = rng.normal(0.0005, 0.01, 2500)
    stopped = (r < -0.01) & (rng.random(2500) >= 0.55)
    price = rng.uniform(5, 500, 2500)
    r[stopped] = (price[stopped] * 0.99) / price[stopped] - 1  # -1% to within 1e-16
    assert len(set(r[stopped])) > 1
    assert tail_fit(r, paths=10)["note"] == AT_LIMIT
    assert tail_thresholds(r, counts=(250,))["note"][0] == AT_LIMIT


def test_a_short_run_can_reach_the_limit_without_a_ceiling() -> None:
    short = 0.01 * np.random.default_rng(20).standard_t(4, 250)  # fat-tailed, 25 tail days
    assert tail_fit(short, paths=2)["note"] == AT_LIMIT


def test_range_leaves_out_histories_fitted_at_a_limit() -> None:
    out = tail_fit(np.random.default_rng(2).normal(0.0, 0.01, 500), paths=100)
    assert out["xi"] == pytest.approx(-0.448, abs=5e-3)
    assert (out["xi_lo"], out["xi_hi"]) == (None, None)  # near half of them sit at -0.5
    assert "no range" in str(out["note"])


def test_tail_fit_gives_no_range_when_histories_lack_a_tail() -> None:
    rng = np.random.default_rng(1)
    r = np.abs(rng.normal(0.0, 0.01, 2000))
    bad = rng.choice(2000, 204, replace=False)  # 10.2% losing days against a 10% tail
    r[bad] = -0.01 * np.abs(rng.standard_t(4, 204))
    out = tail_fit(r, paths=100)
    assert out["xi"] is not None
    assert (out["xi_lo"], out["xi_hi"]) == (None, None)
    assert "no range" in str(out["note"])


def test_tail_thresholds_rows() -> None:
    r = _pareto_losses(0.3, 5000, 0)
    table = tail_thresholds(r, counts=(100, 500, 6000))
    assert table["exceedances"].to_list() == [100, 500]
    assert table["threshold"][0] > table["threshold"][1]
    assert table["xi"][1] == tail_fit(r, paths=2)["xi"]
    assert table["hill"].to_list() == pytest.approx([0.3, 0.3], abs=0.1)
    assert table["note"].to_list() == ["", ""]
    assert tail_thresholds([0.01, 0.02, 0.03]).height == 0


def test_tail_thresholds_follow_the_event_rules() -> None:
    r = np.random.default_rng(4).normal(0.001, 0.005, 1000)
    r[500:530] = -np.linspace(0.05, 0.08, 30)  # the thirty worst days are one episode
    table = tail_thresholds(r, counts=(25, 100))
    assert table["events"][0] == 1
    assert (table["xi"][0], table["note"][0]) == (None, "not enough data")
    assert table["xi"][1] is not None
    six = tail_thresholds(_spread(LOSSES, 57), counts=(6,))
    assert (six["events"][0], six["note"][0]) == (6, "few tail events")
