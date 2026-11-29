"""Risk page: one ticket through the risk framework (knowledge/context/risk-framework.md).

Every number is computed by the ``risk`` tool; this page only converts units (percent, days) and
lays the result out. Nothing is stored: tickets and positions do not live in this repo.
"""

from __future__ import annotations

import math
from typing import Any

import risk

DAYS = 252  # trading days in a year, to annualise and to turn annual volatility into daily

# name: (label, default, step). Percentages are of notional unless the label says of the book.
# gamma and the drawdown limit are placeholders: the fund has not set them yet (ADR-0018).
INPUTS: dict[str, tuple[str, float, float]] = {
    "gain": ("G: gain at the target, after costs (%)", 30.0, 0.5),
    "loss": ("L: loss at the exit, after costs (%)", 40.0, 0.5),
    "p": ("p: our probability of being right (%)", 70.0, 1.0),
    "pi": ("π: how often trades like this work (%, 0 if unknown)", 62.0, 1.0),
    "horizon": ("T: horizon (trading days)", 126.0, 1.0),
    "vol": ("σ: the position's volatility (% a year)", 60.0, 1.0),
    "overlap": ("B_right − B_wrong: rest of the book (% of the book)", 0.0, 0.5),
    "gamma": ("γ: risk aversion (placeholder, not yet set)", 4.0, 0.5),
    "limit": ("D: drawdown limit (% of the book, placeholder)", 20.0, 1.0),
    "drawdown": ("Drawdown now (% of the book)", 0.0, 0.5),
    "against": ("Trends against the trade (0 to 3)", 0.0, 1.0),
    "elapsed": ("Trading days since entry", 0.0, 1.0),
    "move": ("Move since entry (%, negative is a loss)", 0.0, 0.5),
}
DEFAULTS = {name: default for name, (_, default, _) in INPUTS.items()}
LOSS_STEPS = ["nothing", "logged", "member reviews", "member and one other review", "trade closes"]


def assess(ticket: dict[str, float]) -> dict[str, Any]:
    """The framework's numbers for one ticket; ``ticket`` has the keys of ``INPUTS``."""
    t = {**DEFAULTS, **ticket}
    gain, loss, p = t["gain"] / 100, t["loss"] / 100, t["p"] / 100
    pi = t["pi"] / 100 if t["pi"] > 0 else None
    p_star = risk.break_even(gain, loss)
    ev = risk.ev(p, gain, loss)
    edge, premium, view = risk.edge(p, p_star, pi)
    s_star = risk.kelly(p, p_star)
    beta = risk.beta(p_star, t["overlap"] / 100, 0.0)
    trend = 1 - min(3, max(0, round(t["against"]))) / 4
    confidence = risk.confidence(
        t["move"] / 100, ev, t["elapsed"], t["horizon"], t["vol"] / 100 / math.sqrt(DAYS)
    )
    m = risk.momentum(trend, confidence)
    c = risk.cushion(t["drawdown"] / 100, t["limit"] / 100)
    s = risk.size(s_star, t["gamma"], m, c, beta)
    per_unit = risk.per_unit_risk(p, p_star)
    return {
        "p_star": p_star, "ev": ev, "edge": edge, "premium": premium, "view": view,
        "has_pi": pi is not None, "per_unit": per_unit,
        "per_unit_year": per_unit * DAYS / t["horizon"],
        "passive": risk.per_unit_risk(pi, p_star) if pi is not None else None,
        "s_star": s_star, "s_gamma": s_star / t["gamma"], "beta": beta, "trend": trend,
        "confidence": confidence, "m": m, "c": c, "size": s, "notional": s / loss,
        "loss_step": risk.loss_step(-t["move"] / 100, loss),
    }  # fmt: skip


def _pct(x: float, digits: int = 1) -> str:
    return f"{x * 100:.{digits}f}%"


def rows(ticket: dict[str, float] | None = None) -> list[dict]:
    """One row per number, in the framework's order; the default ticket when none is given."""
    a = assess(ticket or {})
    step = a["loss_step"]
    table = [
        (1, "Break-even probability p*", _pct(a["p_star"]), "what the price needs"),
        (1, "Edge p − p*", f"{a['edge'] * 100:+.1f} points", "must be above zero"),
        (1, "Premium π − p*", f"{a['premium'] * 100:+.1f} points" if a["has_pi"] else "π not given",
         "paid for bearing the risk"),
        (1, "View p − π", f"{a['view'] * 100:+.1f} points", "needs a stated reason"),
        (1, "Expected value", _pct(a["ev"]), "of notional, after costs"),
        (1, "EV per unit of risk p / p* − 1", f"{a['per_unit']:.3f}",
         f"{a['per_unit_year']:.3f} a year"),
        (1, "Same risk held passively π / p* − 1",
         f"{a['passive']:.3f}" if a["passive"] is not None else "π not given", "the trade must beat this"),
        (2, "Kelly size s*", _pct(a["s_star"]), "of the book lost if wrong, at full Kelly"),
        (2, "After risk aversion s* / γ", _pct(a["s_gamma"], 2), ""),
        (2, "Overlap β", _pct(a["beta"], 2), "what the book already holds of this bet"),
        (3, "Trend step", f"{a['trend']:g}", "a quarter off per trend against us"),
        (3, "Confidence step", f"{a['confidence']:g}", "the move against what our view predicted"),
        (3, "Momentum m", f"{a['m']:g}", "the lower of the two, never below ¼"),
        (3, "Cushion c", f"{a['c']:g}", "share of the drawdown budget left, in quarters"),
        (3, "Loss ladder", f"step {step} of 4", LOSS_STEPS[step]),
        (2, "Size held s = m · c · s* / γ − β", _pct(a["size"], 2), "of the book lost if wrong"),
        (2, "Notional", _pct(a["notional"], 1), "of the book: s divided by L"),
    ]  # fmt: skip
    return [{"pillar": p, "number": n, "value": v, "meaning": d} for p, n, v, d in table]


def controls(mo: Any) -> Any:
    """The ticket inputs, made once in their own cell of app.py so that they stay reactive."""
    return mo.ui.dictionary(
        {
            name: mo.ui.number(value=default, step=step, label=label)
            for name, (label, default, step) in INPUTS.items()
        },
        label="Ticket",
    )


def render(mo: Any, filters: dict) -> Any:
    try:
        ticket = {k: float(v) for k, v in (filters.get("ticket") or {}).items() if v is not None}
        a, data = assess(ticket), rows(ticket)
    except (ValueError, ZeroDivisionError) as e:
        return mo.callout(mo.md(f"This ticket cannot be assessed: {e}."), kind="warn")
    if a["edge"] <= 0:
        verdict, kind = (
            "No trade: our probability is not above break-even, so EV is not positive.",
            "danger",
        )
    elif a["passive"] is not None and a["per_unit"] <= a["passive"]:
        verdict, kind = "+EV, but no better than holding the same risk passively.", "warn"
    elif a["size"] <= 0:
        verdict, kind = (
            "+EV, but the size is zero: the cushion is spent or the book already holds it.",
            "warn",
        )
    else:
        verdict, kind = (
            f"+EV. Risk {_pct(a['size'], 2)} of the book, a notional of {_pct(a['notional'])}.",
            "success",
        )  # fmt: skip
    head = mo.md(
        "One ticket through the risk framework (`knowledge/context/risk-framework.md`). "
        "γ and D are placeholders until the fund sets them; nothing entered here is stored."
    )
    return mo.vstack(
        [
            head,
            mo.callout(mo.md(f"**{verdict}**"), kind=kind),
            mo.ui.table(data, selection=None, page_size=len(data)),
        ]
    )
