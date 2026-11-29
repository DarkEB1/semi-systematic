"""Pillar 2: bet in proportion to the edge, and never enough to end us."""

from __future__ import annotations

import math


def kelly(p: float, p_star: float) -> float:
    """``s* = (p − p*) / (1 − p*)``: the share of the book to lose if wrong that maximises growth.

    Zero when there is no edge (``p <= p*``).
    """
    if not 0 <= p <= 1 or not 0 <= p_star < 1:
        raise ValueError("p must be in [0, 1] and p_star in [0, 1)")
    return max(0.0, (p - p_star) / (1 - p_star))


def growth(s: float, p: float, gain: float, loss: float) -> float:
    """``g(s) = p·ln(1 + s·G/L) + (1 − p)·ln(1 − s)``: long-run growth of the book at size s."""
    if not 0 <= s < 1:
        raise ValueError("s is the share of the book lost if wrong: 0 <= s < 1")
    return p * math.log1p(s * gain / loss) + (1 - p) * math.log1p(-s)


def beta(p_star: float, book_if_right: float, book_if_wrong: float) -> float:
    """``β = p* × (B_right − B_wrong)``: how much of this bet the book already carries.

    ``book_if_right`` and ``book_if_wrong`` are the return of the rest of the book, as a share of
    the book, when this trade is right and when it is wrong. It is the two-outcome form of
    ``Cov(trade, book) / Var(trade)``.
    """
    return p_star * (book_if_right - book_if_wrong)


def size(s_star: float, gamma: float, m: float = 1.0, c: float = 1.0, beta: float = 0.0) -> float:
    """``s = m · c · s* / γ − β``, floored at zero: the share of the book to lose if wrong.

    ``gamma`` is the fund's risk aversion (1 is full Kelly, 2 is half), ``m`` the trade's momentum
    step, ``c`` the book's cushion step and ``beta`` the overlap with the book. A negative beta
    (a trade that hedges the book) sizes the trade up, but never from nothing: with no edge or
    no cushion the size is zero whatever beta is.
    """
    if gamma <= 0:
        raise ValueError("gamma must be positive")
    if not 0 <= m <= 1 or not 0 <= c <= 1:
        raise ValueError("m and c are steps between 0 and 1")
    if m * c * s_star <= 0:
        return 0.0
    return max(0.0, m * c * s_star / gamma - beta)
