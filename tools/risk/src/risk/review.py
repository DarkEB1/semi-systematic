"""Pillar 3: let the market tell us when we are wrong. Ladders move in steps of a quarter."""

from __future__ import annotations

import math
from collections.abc import Sequence

_EPS = 1e-9  # so that a value sitting exactly on a step counts as having reached it


def _quarters(x: float) -> int:
    """How many whole quarters x holds, from 0 to 4."""
    return max(0, min(4, math.floor(x * 4 + _EPS)))


def trend(values: Sequence[float], horizon: int) -> float:
    """The trend step: 1 less a quarter for each of three trends against the position.

    ``values`` is the position's value per observation, oldest first, the last being today's; it
    should reach back at least ``horizon`` observations, so it normally starts before entry. The
    three trends compare today's value with its average over the last quarter, half and whole of
    ``horizon``; a window longer than the history uses the history there is.
    """
    if not values or horizon < 1:
        raise ValueError("trend needs at least one value and a horizon of at least 1")
    today = values[-1]
    against = 0
    for window in (max(1, round(horizon / 4)), max(1, round(horizon / 2)), horizon):
        recent = values[-window:]
        against += today < sum(recent) / len(recent)
    return 1 - against / 4


def confidence(move: float, ev: float, elapsed: float, horizon: float, sigma: float) -> float:
    """The confidence step: how the move since entry compares with what our view predicted.

    ``move`` is the change in the position's value since entry and ``ev`` the expected value on
    the ticket, in the same unit. ``elapsed`` and ``horizon`` share a time unit, and ``sigma`` is
    the position's volatility per square root of that unit. With ``z = move / (σ·√t)`` and
    ``d = (EV·t/T) / (σ·√t)``: ``ln LR = d·(z − d/2)``, ``w = LR / (1 + LR)``, and the result is
    ``2w`` capped at 1 and rounded down to a quarter. It assumes normal moves, so it overreacts to
    jumps, on the side of cutting.
    """
    if elapsed < 0 or horizon <= 0 or sigma <= 0:
        raise ValueError("elapsed must be >= 0, horizon and sigma positive")
    if elapsed == 0:
        return 1.0
    scale = sigma * math.sqrt(elapsed)
    z, d = move / scale, (ev * elapsed / horizon) / scale
    w = 1 / (1 + math.exp(-d * (z - d / 2)))
    return _quarters(min(1.0, 2 * w)) / 4


def momentum(trend_step: float, confidence_step: float) -> float:
    """``m``: the lower of the trend and confidence steps, and never below a quarter."""
    return max(0.25, min(trend_step, confidence_step))


def cushion(drawdown: float, limit: float) -> float:
    """``c``: 1 less a quarter for each quarter of the drawdown limit ``D`` used; 0 at the limit.

    ``drawdown`` is the book's fall from its peak as a positive share, ``limit`` is ``D``.
    """
    if limit <= 0 or drawdown < 0:
        raise ValueError("limit must be positive and drawdown >= 0")
    return 1 - _quarters(drawdown / limit) / 4


def loss_step(lost: float, loss: float) -> int:
    """The loss ladder step, 0 to 4: 1 logged, 2 member reviews, 3 two review, 4 the trade closes.

    ``lost`` is the loss so far and ``loss`` is ``L``, in the same unit. It forces reviews and
    never changes size.
    """
    if loss <= 0:
        raise ValueError("loss must be positive")
    return _quarters(max(0.0, lost) / loss)


def brier(probabilities: Sequence[float], outcomes: Sequence[int]) -> float:
    """``B = average of (p − o)²`` with ``o`` 1 if the trade was right and 0 if wrong.

    Compute it for our ``p`` and for the price's ``p*``: if ours is not lower, no edge is shown.
    """
    if not probabilities or len(probabilities) != len(outcomes):
        raise ValueError("brier needs one outcome per probability, and at least one")
    return sum((p - o) ** 2 for p, o in zip(probabilities, outcomes, strict=True)) / len(outcomes)


def surprise(pnl: Sequence[float], ev: Sequence[float], variance: Sequence[float]) -> float:
    """``Z = (Σ P&L − Σ EV) / √(Σ variance)`` over closed trades, all at the size held.

    A trade's variance is ``p·(1 − p)·(G + L)²``. Well below zero: losses beyond what luck allows.
    """
    total = sum(variance)
    if total <= 0 or not len(pnl) == len(ev) == len(variance):
        raise ValueError("surprise needs equal-length inputs and a positive total variance")
    return (sum(pnl) - sum(ev)) / math.sqrt(total)
