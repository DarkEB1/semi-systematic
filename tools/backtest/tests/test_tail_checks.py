"""tail_checks: the tail per part of a run and a fit held out on the rest."""

from __future__ import annotations

import math

import numpy as np
import polars as pl
import pytest
from backtest import tail_diagnostics, tail_fit, tail_holdout, tail_risk, tail_stability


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


def test_diagnostics_by_hand() -> None:
    r = np.full(40, 0.01)
    r[np.arange(12) * 3] = -0.01 * np.arange(1, 13)  # losses of 1% to 12%
    out = tail_diagnostics(r)  # four fitted days, so thresholds among the worst eight
    assert list(out) == ["fit", "mean_excess", "survival", "quantiles"]
    assert out["mean_excess"].rows() == [
        (pytest.approx(0.04), pytest.approx(0.045), 8),
        (pytest.approx(0.05), pytest.approx(0.040), 7),
        (pytest.approx(0.06), pytest.approx(0.035), 6),
        (pytest.approx(0.07), pytest.approx(0.030), 5),
    ]
    assert out["survival"]["loss"].to_list() == pytest.approx([0.09, 0.10, 0.11, 0.12])
    assert out["survival"]["share_beyond"].to_list() == pytest.approx(
        [4 / 40, 3 / 40, 2 / 40, 1 / 40]
    )
    assert out["fit"].row(0, named=True)["threshold"] == pytest.approx(0.08)
    assert out["fit"]["note"][0] == "not enough data"  # the four days are within one event
    assert out["survival"]["fitted"].null_count() == 4
    assert out["quantiles"].height == 0


def test_mean_excess_tells_the_tail() -> None:
    rng = np.random.default_rng(0)
    flat = tail_diagnostics(-rng.exponential(0.01, 20000))["mean_excess"]
    assert flat["mean_excess"][0] == pytest.approx(0.01, rel=0.05)  # an exponential tail: flat
    assert flat["mean_excess"][-500] == pytest.approx(0.01, rel=0.15)
    heavy = tail_diagnostics(-0.001 * (1 + rng.pareto(1 / 0.3, 20000)))["mean_excess"]
    slope = np.polyfit(heavy["threshold"][:3500], heavy["mean_excess"][:3500], 1)[0]
    assert slope == pytest.approx(0.3 / 0.7, rel=0.2)  # a power tail: rising, slope xi / (1 - xi)
    assert heavy["count"].to_list() == list(range(4000, 4, -1))


def test_fitted_curves_run_through_the_points() -> None:
    r = -0.01 * np.random.default_rng(1).standard_t(4, 5000)
    out = tail_diagnostics(r)
    fit = tail_fit(r, paths=1)
    assert out["fit"]["xi"][0] == fit["xi"]
    assert out["fit"]["note"][0] == ""
    survival = out["survival"]
    assert survival.height == 500
    assert survival["share_beyond"][0] == pytest.approx(0.1)
    assert survival["share_beyond"][-1] == pytest.approx(1 / 5000)
    body = survival[:450]  # all but the fifty largest
    assert (body["fitted"] / body["share_beyond"]).to_numpy() == pytest.approx(1.0, abs=0.12)
    quantiles = out["quantiles"]
    assert quantiles["observed"].to_list() == survival["loss"].to_list()
    assert (quantiles["fitted"][:450] / quantiles["observed"][:450]).to_numpy() == pytest.approx(
        1.0, abs=0.05
    )
    assert quantiles["fitted"].is_sorted()
    first = fit["threshold"] + fit["beta"] / fit["xi"] * ((1 - 0.5 / 500) ** -fit["xi"] - 1)  # type: ignore[operator]
    assert quantiles["fitted"][0] == pytest.approx(first)


def test_diagnostics_without_a_tail() -> None:
    out = tail_diagnostics(np.full(100, 0.001))
    assert out["fit"]["note"][0] == "not enough data"
    assert [out[name].height for name in ("mean_excess", "survival", "quantiles")] == [0, 0, 0]
    short = tail_diagnostics(0.01 * np.random.default_rng(0).standard_t(4, 400), share=0.05)
    assert short["fit"]["note"][0] == "few tail events"
    assert short["survival"].height == 20


def test_mean_excess_with_tied_losses() -> None:
    rng = np.random.default_rng(3)
    r = 0.01 * rng.standard_t(4, 5000)
    stopped = (r < -0.02) & (rng.random(5000) >= 0.2)
    r[stopped] = -0.02  # a 2% stop that one breach in five gaps through
    table = tail_diagnostics(r)["mean_excess"]
    assert table["threshold"].is_unique().all()
    loss = -r
    for u, mean_excess, count in table.filter(pl.col("threshold") >= 0.02).head(3).rows():
        assert count == int((loss > u).sum())
        assert mean_excess == pytest.approx(float((loss[loss > u] - u).mean()))
    capped = tail_diagnostics(np.maximum(0.01 * rng.standard_t(4, 5000), -0.02))["mean_excess"]
    assert capped["mean_excess"].min() > 0  # no row for a level that no day exceeds


def test_mean_excess_keeps_to_losses_and_to_the_run() -> None:
    few = np.r_[np.full(89, 0.01), -0.01 * np.arange(1, 12)]  # eleven losing days of a hundred
    table = tail_diagnostics(few)["mean_excess"]
    assert table["count"].to_list() == [10, 9, 8, 7, 6, 5]  # a gain is never a threshold
    assert table["threshold"].min() == pytest.approx(0.01)
    whole = tail_diagnostics(-0.01 * np.arange(1, 21), share=0.6)["mean_excess"]
    assert whole["count"].to_list() == list(range(19, 4, -1))  # the run has twenty days
