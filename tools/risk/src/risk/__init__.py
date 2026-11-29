"""risk: the fund's risk framework as functions (knowledge/context/risk-framework.md, ADR-0018).

A tool: an isolated package that takes its inputs as arguments and knows nothing about the
repository around it. Contract: tools/README.md.

A trade gains ``gain`` if right and loses ``loss`` if wrong, both positive, after costs and in
the same unit. ``p`` is our probability of being right. A size is the share of the book lost if
wrong, never notional.

    from risk import break_even, kelly, size

    p_star = break_even(gain=3, loss=4)  # what the price needs
    s = size(kelly(0.70, p_star), gamma=4, m=0.75, c=1.0, beta=0.0)

Pillar 1 is ``break_even``, ``ev``, ``edge``, ``per_unit_risk``. Pillar 2 is ``kelly``,
``growth``, ``beta``, ``size``. Pillar 3 is ``trend``, ``confidence``, ``momentum``, ``cushion``,
``loss_step``, ``brier`` and ``surprise``.
"""

from __future__ import annotations

from risk.edge import break_even, edge, ev, per_unit_risk
from risk.review import brier, confidence, cushion, loss_step, momentum, surprise, trend
from risk.sizing import beta, growth, kelly, size

__version__ = "0.1.0"
__all__ = [
    "beta",
    "break_even",
    "brier",
    "confidence",
    "cushion",
    "edge",
    "ev",
    "growth",
    "kelly",
    "loss_step",
    "momentum",
    "per_unit_risk",
    "size",
    "surprise",
    "trend",
]
