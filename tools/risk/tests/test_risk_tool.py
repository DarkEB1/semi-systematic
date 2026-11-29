"""risk: hand-computed cases; tests run without the repository, the bucket or .env."""

from __future__ import annotations

import math

import pytest
import risk
from risk import (
    beta,
    break_even,
    brier,
    confidence,
    cushion,
    edge,
    ev,
    growth,
    kelly,
    loss_step,
    momentum,
    per_unit_risk,
    size,
    surprise,
    trend,
)

# One trade used throughout: gain 3, lose 4, we say 70%, trades like it work 62% of the time.
G, L, P, PI = 3.0, 4.0, 0.70, 0.62
P_STAR = 4 / 7


def test_public_api() -> None:
    assert risk.__version__
    assert all(hasattr(risk, name) for name in risk.__all__)


def test_pillar_1_on_one_trade() -> None:
    assert break_even(G, L) == pytest.approx(P_STAR)
    assert ev(P, G, L) == pytest.approx(0.9)  # 0.7 x 3 - 0.3 x 4
    assert ev(P, G, L) == pytest.approx((P - P_STAR) * (G + L))
    total, premium, view = edge(P, P_STAR, PI)
    assert (total, premium, view) == pytest.approx((P - P_STAR, PI - P_STAR, 0.08))
    assert premium + view == pytest.approx(total)
    assert edge(P, P_STAR) == pytest.approx((P - P_STAR, 0.0, P - P_STAR))
    assert per_unit_risk(P, P_STAR) == pytest.approx(0.9 / 4)  # EV / L


def test_no_edge_means_zero_ev_and_zero_size() -> None:
    assert ev(P_STAR, G, L) == pytest.approx(0.0)
    assert kelly(P_STAR, P_STAR) == 0.0
    assert kelly(0.5, P_STAR) == 0.0  # below break-even: never a negative size


def test_kelly_is_the_size_that_maximises_growth() -> None:
    s_star = kelly(P, P_STAR)
    assert s_star == pytest.approx(0.3)  # (0.7 - 4/7) / (3/7)
    best = growth(s_star, P, G, L)
    assert best > growth(s_star - 0.01, P, G, L)
    assert best > growth(s_star + 0.01, P, G, L)
    assert growth(0.0, P, G, L) == 0.0


def test_beta_of_a_copy_of_the_trade_is_its_size() -> None:
    held = 0.05  # the book already loses 5% if this trade is wrong
    right, wrong = held * G / L, -held
    assert beta(P_STAR, right, wrong) == pytest.approx(held)
    assert beta(P_STAR, 0.0, 0.0) == 0.0
    assert beta(P_STAR, -0.01, 0.02) < 0  # the book does better when the trade is wrong: a hedge


def test_size_rule() -> None:
    assert size(0.3, gamma=2) == pytest.approx(0.15)
    assert size(0.3, gamma=2, m=0.5, c=0.5) == pytest.approx(0.0375)
    assert size(0.3, gamma=2, beta=0.05) == pytest.approx(0.10)
    assert size(0.3, gamma=2, beta=-0.05) == pytest.approx(0.20)  # a hedge is sized up
    assert size(0.3, gamma=2, beta=0.5) == 0.0
    # a second copy of a trade already held at s*/gamma gets nothing
    assert size(0.3, gamma=4, beta=0.3 / 4) == pytest.approx(0.0)
    # a hedge is not sized from nothing: no edge, or no cushion, is no trade
    assert size(0.0, gamma=2, beta=-0.05) == 0.0
    assert size(0.3, gamma=2, c=0.0, beta=-0.05) == 0.0
    with pytest.raises(ValueError):
        size(0.3, gamma=0)


def test_trend_counts_the_windows_against_us() -> None:
    assert trend([1, 2, 3, 4, 5, 6, 7, 8], horizon=8) == 1.0  # above every average
    assert trend([8, 7, 6, 5, 4, 3, 2, 1], horizon=8) == 0.25  # below every average
    # today 5: above the last 2 (4.5), below the last 4 (6.0) and the last 8 (6.0)
    assert trend([4, 5, 6, 7, 9, 8, 4, 5], horizon=8) == 0.5
    assert trend([3.0], horizon=20) == 1.0  # no history: nothing is against us


def test_confidence_steps() -> None:
    # sigma 1 over elapsed 1, horizon 1: d = ev, z = move
    assert (
        confidence(move=0.5, ev=1.0, elapsed=1, horizon=1, sigma=1) == 1.0
    )  # half of what we said
    assert confidence(move=0.0, ev=1.0, elapsed=1, horizon=1, sigma=1) == 0.75  # 2w = 0.755
    assert confidence(move=-1.0, ev=1.0, elapsed=1, horizon=1, sigma=1) == 0.25  # 2w = 0.365
    assert confidence(move=-3.0, ev=1.0, elapsed=1, horizon=1, sigma=1) == 0.0
    assert confidence(move=-5.0, ev=1.0, elapsed=0, horizon=1, sigma=1) == 1.0  # at entry
    # the same loss is judged harder against a bigger claim
    small = confidence(move=-0.5, ev=0.5, elapsed=1, horizon=1, sigma=1)
    big = confidence(move=-0.5, ev=2.0, elapsed=1, horizon=1, sigma=1)
    assert big < small


def test_momentum_is_the_lower_and_never_below_a_quarter() -> None:
    assert momentum(1.0, 0.5) == 0.5
    assert momentum(0.75, 1.0) == 0.75
    assert momentum(0.25, 0.0) == 0.25


def test_cushion_and_loss_ladders_move_in_quarters() -> None:
    limit = 0.20
    assert [cushion(d, limit) for d in (0.0, 0.049, 0.05, 0.10, 0.15, 0.20, 0.30)] == [
        1.0, 1.0, 0.75, 0.5, 0.25, 0.0, 0.0,
    ]  # fmt: skip
    assert [loss_step(x, 4.0) for x in (-1.0, 0.9, 1.0, 2.0, 3.0, 4.0, 9.0)] == [
        0,
        0,
        1,
        2,
        3,
        4,
        4,
    ]


def test_brier_scores_us_against_the_price() -> None:
    outcomes = [1, 1, 0, 1]
    ours = brier([0.7, 0.7, 0.7, 0.7], outcomes)
    price = brier([P_STAR] * 4, outcomes)
    assert ours == pytest.approx((3 * 0.09 + 0.49) / 4)
    assert ours < price
    with pytest.raises(ValueError):
        brier([0.5], [1, 0])


def test_surprise_is_zero_when_results_match_what_we_said() -> None:
    variance = P * (1 - P) * (G + L) ** 2
    assert surprise([0.9, 0.9], [0.9, 0.9], [variance, variance]) == 0.0
    lost_both = surprise([-L, -L], [0.9, 0.9], [variance, variance])
    assert lost_both == pytest.approx((-8 - 1.8) / math.sqrt(2 * variance))
    assert lost_both < -2


def test_bad_inputs_raise() -> None:
    for call in (
        lambda: break_even(0, 4),
        lambda: ev(1.2, 3, 4),
        lambda: per_unit_risk(0.5, 0.0),
        lambda: kelly(0.5, 1.0),
        lambda: growth(1.0, 0.5, 3, 4),
        lambda: cushion(0.1, 0.0),
        lambda: loss_step(1.0, 0.0),
        lambda: trend([], 5),
        lambda: confidence(0.0, 1.0, 1, 1, 0.0),
    ):
        with pytest.raises(ValueError):
            call()
