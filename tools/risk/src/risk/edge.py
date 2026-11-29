"""Pillar 1: only bet when the price is wrong in our favour."""

from __future__ import annotations


def _check(gain: float, loss: float) -> None:
    if gain <= 0 or loss <= 0:
        raise ValueError("gain and loss must both be positive (loss is what we pay if wrong)")


def _probability(name: str, p: float) -> None:
    if not 0 <= p <= 1:
        raise ValueError(f"{name} must be a probability between 0 and 1")


def break_even(gain: float, loss: float) -> float:
    """``p* = L / (G + L)``: how often the trade must work to break even. A fact of the price."""
    _check(gain, loss)
    return loss / (gain + loss)


def ev(p: float, gain: float, loss: float) -> float:
    """``EV = p·G − (1 − p)·L``, in the unit of gain and loss. Equals ``(p − p*)·(G + L)``."""
    _check(gain, loss)
    _probability("p", p)
    return p * gain - (1 - p) * loss


def edge(p: float, p_star: float, pi: float | None = None) -> tuple[float, float, float]:
    """``(edge, premium, view)`` with ``edge = p − p*``, ``premium = π − p*``, ``view = p − π``.

    ``pi`` is how often trades of this kind work. Without it the whole edge is counted as view.
    """
    for name, value in (("p", p), ("p_star", p_star)):
        _probability(name, value)
    if pi is None:
        return p - p_star, 0.0, p - p_star
    _probability("pi", pi)
    return p - p_star, pi - p_star, p - pi


def per_unit_risk(p: float, p_star: float) -> float:
    """``EV / L = p / p* − 1``: expected value per unit of risk, the number trades are compared on.

    Pass ``pi`` as ``p`` for what holding the same risk passively earns.
    """
    _probability("p", p)
    if not 0 < p_star <= 1:
        raise ValueError("p_star must be above 0 and at most 1")
    return p / p_star - 1
