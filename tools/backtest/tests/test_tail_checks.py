"""tail_checks: the tail per part of a run and a fit held out on the rest."""

from __future__ import annotations

import math

import numpy as np
import pytest
from backtest import tail_fit, tail_holdout, tail_risk, tail_stability


def _calm_then_wild(seed: int = 0) -> np.ndarray:
    rng = np.random.default_rng(seed)
    return np.r_[rng.normal(0.0, 0.005, 1500), rng.normal(0.0, 0.02, 1500)]


def test_stability_counts_by_hand() -> None:
    r = np.full(40, 0.01)
    r[[2, 5, 25, 30, 35, 38]] = [-0.01, -0.03, -0.02, -0.04, -0.05, -0.06]
    table = tail_stability(r, share=0.1, periods_per_year=10)  # threshold: the 5th worst, 0.02
    assert table.columns == [
        "part",
        "start",
        "end",
        "days",
        "exceedances",
        "per_year",
        "xi",
        "note",
    ]
    assert table.select("part", "start", "end", "days").rows() == [(1, 0, 19, 20), (2, 20, 39, 20)]
    assert table["exceedances"].to_list() == [1, 3]
    assert table["per_year"].to_list() == pytest.approx([0.5, 1.5])
    assert table["xi"].to_list() == [None, None]
    assert table["note"].to_list() == ["not enough data"] * 2


def test_stability_shows_a_change_of_regime() -> None:
    table = tail_stability(_calm_then_wild())
    assert table["exceedances"].sum() == 300  # the worst tenth of 3000 days
    assert table["exceedances"][0] < 30 < 270 < table["exceedances"][1]
    assert table["per_year"][1] == pytest.approx(table["exceedances"][1] / 1500 * 252)
    assert table["note"].to_list() == ["", ""]


def test_stability_on_a_steady_run() -> None:
    r = 0.01 * np.random.default_rng(1).standard_t(4, 4000)
    table = tail_stability(r, parts=4)
    assert table["days"].to_list() == [1000] * 4
    assert table["exceedances"].sum() == 400
    assert max(table["exceedances"]) - min(table["exceedances"]) < 50
    assert table["xi"][2] == tail_fit(r[2000:3000], paths=1)["xi"]


def test_stability_last_part_takes_the_remainder_and_bad_parts_are_refused() -> None:
    r = np.random.default_rng(2).normal(0.0, 0.01, 103)
    table = tail_stability(r, parts=4)
    assert table["days"].to_list() == [25, 25, 25, 28]
    assert (table["start"][3], table["end"][3]) == (75, 102)
    for parts in (1, 0, 52):
        with pytest.raises(ValueError, match="parts"):
            tail_stability(r, parts=parts)
    flat = tail_stability(np.full(100, 0.001))
    assert flat["exceedances"].to_list() == [None, None]
    assert flat["note"].to_list() == ["not enough data"] * 2


def test_holdout_by_hand() -> None:
    r = 0.01 * np.random.default_rng(3).standard_t(4, 4000)
    out = tail_holdout(r, level=0.99)
    var = tail_risk(r[:2000], levels=(0.99,), reference=(), paths=1)["gpd_var"][0]
    breaches = int((-r[2000:] > var).sum())
    assert (out["train_days"], out["test_days"]) == (2000, 2000)
    assert out["var"] == var
    assert out["expected"] == pytest.approx(20.0)
    assert out["breaches"] == breaches
    assert 5 < breaches < 40  # the same law in both halves
    assert out["note"] == ""


def test_holdout_chance_is_the_binomial_tail() -> None:
    r = np.random.default_rng(4).normal(0.0, 0.01, 2000)
    out = tail_holdout(r, level=0.975, train=0.75)
    assert (out["train_days"], out["test_days"]) == (1500, 500)
    n, p, seen = 500, 0.025, int(out["breaches"])  # type: ignore[arg-type]
    exact = sum(math.comb(n, j) * p**j * (1 - p) ** (n - j) for j in range(seen, n + 1))
    assert out["chance_of_as_many"] == pytest.approx(exact, rel=1e-6)


def test_holdout_catches_a_riskier_second_half() -> None:
    out = tail_holdout(_calm_then_wild())
    assert out["breaches"] > 10 * out["expected"]  # type: ignore[operator]
    assert out["chance_of_as_many"] < 1e-6  # type: ignore[operator]
    calm = tail_holdout(_calm_then_wild()[::-1].copy())  # wild first: too few breaches after
    assert calm["breaches"] == 0
    assert calm["chance_of_as_many"] == pytest.approx(1.0)


def test_holdout_without_a_fit_and_with_bad_arguments() -> None:
    r = np.r_[np.full(300, 0.001), np.random.default_rng(5).normal(0.0, 0.01, 300)]
    out = tail_holdout(r)
    assert (out["var"], out["breaches"], out["chance_of_as_many"]) == (None, None, None)
    assert out["note"] == "not enough data"
    for train in (0.0, 1.0, 0.001):
        with pytest.raises(ValueError, match="train"):
            tail_holdout(r, train=train)


def test_a_figure_from_few_events_is_flagged() -> None:
    r = 0.01 * np.random.default_rng(0).standard_t(4, 400)  # 15 separate events per half
    table = tail_stability(r)
    assert table["xi"].null_count() == 0
    assert table["note"].to_list() == ["few tail events"] * 2
    out = tail_holdout(r)
    assert out["var"] is not None
    assert out["note"] == "few tail events"


def test_holdout_says_why_a_level_has_no_figure() -> None:
    r = 0.01 * np.random.default_rng(0).standard_t(4, 400)
    far = tail_holdout(r, level=0.9999)
    assert far["var"] is None
    assert far["note"] == "few tail events; beyond ten times the length of the run: no figure"
    near = tail_holdout(r, level=0.9)
    assert near["note"] == "few tail events; inside the threshold of the fit: no figure"
    long = 0.01 * np.random.default_rng(0).standard_t(4, 4000)
    assert tail_holdout(long, level=0.9)["note"] == "inside the threshold of the fit: no figure"
    assert tail_holdout(long)["note"] == ""


def test_share_and_train_are_used_as_given() -> None:
    r = 0.01 * np.random.default_rng(1).standard_t(4, 4000)
    table = tail_stability(r, share=0.05)
    assert table["exceedances"].sum() == 200
    assert table["xi"][0] == tail_fit(r[:2000], share=0.05, paths=1)["xi"]
    out = tail_holdout(r, share=0.05)
    assert out["var"] == tail_risk(r[:2000], levels=(0.99,), share=0.05, paths=1)["gpd_var"][0]
    assert out["var"] != tail_holdout(r)["var"]
    assert tail_holdout(r[:100], train=0.29)["train_days"] == 29  # 100 * 0.29 is 28.999...
