"""tail: the generalised Pareto fit on samples with a known shape."""

from __future__ import annotations

import numpy as np
import pytest
from backtest import gpd_fit, tail_fit, tail_thresholds
from scipy.stats import genpareto


def _pareto_losses(xi: float, n: int, seed: int) -> np.ndarray:
    """Returns whose losses are exactly Pareto with tail shape xi (every excess is then GPD)."""
    return -0.001 * (1 + np.random.default_rng(seed).pareto(1 / xi, n))


@pytest.mark.parametrize(("xi", "beta"), [(0.3, 0.01), (0.0, 0.02), (-0.2, 0.01)])
def test_gpd_fit_recovers_known_parameters(xi: float, beta: float) -> None:
    x = genpareto.rvs(xi, scale=beta, size=20000, random_state=1)
    got_xi, got_beta = gpd_fit(x)
    assert got_xi == pytest.approx(xi, abs=0.03)
    assert got_beta == pytest.approx(beta, rel=0.05)


def test_gpd_fit_agrees_with_scipy() -> None:
    x = genpareto.rvs(0.25, scale=0.01, size=400, random_state=3)
    ref_xi, _, ref_beta = genpareto.fit(x, floc=0)
    got_xi, got_beta = gpd_fit(x)
    assert got_xi == pytest.approx(ref_xi, abs=2e-3)
    assert got_beta == pytest.approx(ref_beta, rel=2e-3)


def test_gpd_fit_refuses_bad_input() -> None:
    for bad in ([0.01], [0.0, 0.0], [0.01, -0.01], [0.01, float("nan")]):
        with pytest.raises(ValueError, match="gpd_fit"):
            gpd_fit(bad)


def test_tail_fit_on_a_pareto_tail() -> None:
    out = tail_fit(_pareto_losses(0.3, 5000, 0), paths=200)
    assert out["exceedances"] == 500
    assert out["xi"] == pytest.approx(0.3, abs=0.1)
    assert out["hill"] == pytest.approx(0.3, abs=0.06)
    assert out["xi_lo"] < 0.3 < out["xi_hi"]  # type: ignore[operator]
    assert out["xi_lo"] < out["xi"] < out["xi_hi"]  # type: ignore[operator]
    assert out["note"] == ""


def test_tail_fit_tells_a_thin_tail_from_a_heavy_one() -> None:
    rng = np.random.default_rng(5)
    thin = tail_fit(rng.normal(0.0, 0.01, 5000), paths=50)
    heavy = tail_fit(0.01 * rng.standard_t(3, 5000), paths=50)
    assert thin["xi"] < 0.1 < heavy["xi"]  # type: ignore[operator]


def test_tail_fit_threshold_and_events_by_hand() -> None:
    r = np.full(40, 0.01)
    r[[3, 4, 20, 30]] = [-0.02, -0.05, -0.03, -0.04]
    out = tail_fit(r, share=0.075, paths=10)  # the worst three days: 4, 30 and 20
    assert out["threshold"] == pytest.approx(0.02)
    assert (out["exceedances"], out["events"]) == (3, 3)
    assert out["xi"] is None
    assert out["note"] == "not enough data"


def test_tail_fit_without_losses_in_the_tail() -> None:
    out = tail_fit(np.linspace(0.001, 0.02, 100), paths=10)
    assert (out["threshold"], out["xi"], out["note"]) == (None, None, "not enough data")


def test_tail_fit_flags_few_events() -> None:
    r = np.random.default_rng(2).normal(0.0, 0.01, 120)
    out = tail_fit(r, paths=50)
    assert 5 <= out["events"] < 20  # type: ignore[operator]
    assert out["xi"] is not None
    assert out["note"] == "few tail events, read the range"


def test_tail_thresholds_rows() -> None:
    table = tail_thresholds(_pareto_losses(0.3, 5000, 0), counts=(100, 500, 6000))
    assert table["exceedances"].to_list() == [100, 500]
    assert table["threshold"][0] > table["threshold"][1]
    assert table["xi"][1] == tail_fit(_pareto_losses(0.3, 5000, 0), paths=2)["xi"]
    assert table["hill"].to_list() == pytest.approx([0.3, 0.3], abs=0.1)
    assert tail_thresholds([0.01, 0.02, 0.03]).height == 0
