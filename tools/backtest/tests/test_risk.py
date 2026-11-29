"""risk: the bootstrap's blocks, and VaR, ES and the Sharpe range on series with a known answer."""

from __future__ import annotations

import math

import numpy as np
import numpy.typing as npt
import pytest
from backtest import sharpe_range, var_es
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


def test_same_seed_same_range() -> None:
    r = np.random.default_rng(2).normal(0.0, 0.01, 500)
    assert sharpe_range(r, paths=100, seed=3) == sharpe_range(r, paths=100, seed=3)
    assert sharpe_range(r, paths=100, seed=3) != sharpe_range(r, paths=100, seed=4)


@pytest.mark.parametrize("bad", [[0.01], [0.01, math.nan], [[0.01, 0.02]]])
def test_bad_input_raises(bad: npt.ArrayLike) -> None:
    with pytest.raises(ValueError, match="returns must be"):
        var_es(bad)
