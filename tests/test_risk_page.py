"""The hub's risk page: the default ticket through the risk tool, without marimo."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

# The hub is an app, not an installed package: load the page module by path.
_PAGE = Path(__file__).resolve().parents[1] / "dashboards" / "hub" / "pages" / "risk_ticket.py"
_spec = importlib.util.spec_from_file_location("risk_ticket", _PAGE)
assert _spec and _spec.loader
risk_ticket = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(risk_ticket)


def test_default_ticket() -> None:
    # gain 30%, lose 40%, p 70%, pi 62%, gamma 4, nothing against the trade
    a = risk_ticket.assess({})
    assert a["p_star"] == pytest.approx(4 / 7)
    assert a["ev"] == pytest.approx(0.09)
    assert (a["premium"], a["view"]) == pytest.approx((0.62 - 4 / 7, 0.08))
    assert a["s_star"] == pytest.approx(0.3)
    assert (a["m"], a["c"], a["beta"]) == (1.0, 1.0, 0.0)
    assert a["size"] == pytest.approx(0.075)  # 0.3 / 4
    assert a["notional"] == pytest.approx(0.1875)  # 7.5% at risk / 40% loss


def test_rows_cover_the_three_pillars() -> None:
    data = risk_ticket.rows()
    assert {r["pillar"] for r in data} == {1, 2, 3}
    by_name = {r["number"]: r["value"] for r in data}
    assert by_name["Break-even probability p*"] == "57.1%"
    assert by_name["Size held s = m · c · s* / γ − β"] == "7.50%"


def test_brakes_and_overlap_cut_the_size() -> None:
    assert risk_ticket.assess({"against": 2})["size"] == pytest.approx(0.0375)  # m = 1/2
    assert risk_ticket.assess({"drawdown": 10})["size"] == pytest.approx(0.0375)  # c = 1/2
    assert risk_ticket.assess({"drawdown": 20})["size"] == 0.0  # budget spent
    # the rest of the book does 7 points better when the trade is right: beta = 4/7 x 7% = 4%
    assert risk_ticket.assess({"overlap": 7})["size"] == pytest.approx(0.035)
    # a loss of 20% is half of L (step 2), and well short of what the view predicted
    lost = risk_ticket.assess({"elapsed": 63, "move": -20})
    assert lost["loss_step"] == 2
    assert lost["confidence"] < 1


def test_no_edge_is_no_size() -> None:
    a = risk_ticket.assess({"p": 50})
    assert a["edge"] < 0
    assert a["size"] == 0.0
