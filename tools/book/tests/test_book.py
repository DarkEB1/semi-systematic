"""book: every expected number below is computed by hand in the comment next to it."""

from __future__ import annotations

import datetime as dt

import book
import polars as pl
import pytest
from backtest import Market
from book import journal, reconcile, replay

D1, D2, D3, D4 = (dt.date(2026, 12, d) for d in (1, 2, 3, 4))
SAT = dt.date(2026, 12, 5)
D5 = dt.date(2026, 12, 7)
MARKET = Market(
    {
        "SPY": {D1: 100.0, D2: 110.0, D3: 120.0, D4: 90.0, D5: 90.0},
        "SAP": {D1: 10.0, D2: 10.0, D3: 12.0, D4: 12.0, D5: 12.0},  # quoted in EUR
        "EURUSD": {D1: 1.10, D2: 1.20, D3: 1.20, D4: 1.20, D5: 1.20},
    }
)
N = 0


def ev(day: dt.date, kind: str, book: str = "lucas", **kw: object) -> dict:
    global N
    N += 1
    return {"id": str(N), "date": day, "book": book, "kind": kind, "currency": "USD"} | kw


def sub(day: dt.date, member: str, amount: float, book: str = "lucas") -> dict:
    return ev(day, "capital", book, member=member, amount=amount)


def fill(day: dt.date, inst: str, q: float, px: float, fee: float = 0.0, **kw: object) -> dict:
    return ev(day, "fill", instrument=inst, quantity=q, price=px, fee=fee, **kw)


def at(table: pl.DataFrame, day: dt.date, **where: str) -> dict:
    t = table.filter(pl.col("date") == day)
    for k, v in where.items():
        t = t.filter(pl.col(k) == v)
    assert t.height == 1, t
    return t.row(0, named=True)


def test_import() -> None:
    assert book.__version__ == "0.1.0"
    for name in book.__all__:
        assert hasattr(book, name)


def test_long_realised_and_unrealised_by_hand() -> None:
    b = replay(
        journal(
            [
                sub(D1, "lucas", 1000),
                fill(D1, "SPY", 10, 100, fee=1),  # cash 1000 - 1000 - 1 = -1
                fill(D3, "SPY", -5, 120, fee=1),  # cash -1 + 600 - 1 = 598
            ]
        ),
        MARKET,
    )
    d1, d2, d3 = (at(b.books, d, book="lucas") for d in (D1, D2, D3))
    assert d1["nav"] == pytest.approx(999)  # -1 + 10 * 100
    assert d1["pnl"] == pytest.approx(-1)  # the fee; the 1000 in is a flow
    assert d1["fees"] == pytest.approx(-1)
    assert d2["nav"] == pytest.approx(1099)  # -1 + 10 * 110
    assert d2["unrealised"] == pytest.approx(100)  # 10 * (110 - 100)
    assert d3["realised"] == pytest.approx(100)  # 5 * (120 - 100)
    assert d3["unrealised"] == pytest.approx(100)  # the 5 left: 5 * (120 - 100)
    assert d3["nav"] == pytest.approx(1198)  # 598 + 5 * 120
    assert d3["pnl"] == pytest.approx(99)  # 1198 - 1099: +100 marks, -1 fee
    p = at(b.positions, D3, instrument="SPY")
    assert (p["quantity"], p["avg_cost"]) == pytest.approx((5, 100))  # cost of what is left kept
    r = b.realised.row(0, named=True)
    assert (r["quantity"], r["pnl"], r["date"]) == (-5, pytest.approx(100), D3)


def test_short_cover_and_flip() -> None:
    b = replay(
        journal(
            [
                sub(D1, "lucas", 1000),
                fill(D1, "SPY", -10, 100),  # short 10 at 100
                fill(D4, "SPY", 15, 90),  # cover 10 at 90: +100; then long 5 at 90
            ]
        ),
        MARKET,
    )
    assert at(b.books, D3, book="lucas")["unrealised"] == pytest.approx(-200)  # -10 * (120 - 100)
    assert at(b.books, D4, book="lucas")["realised"] == pytest.approx(100)  # 10 * (100 - 90)
    p = at(b.positions, D4, instrument="SPY")
    assert (p["quantity"], p["avg_cost"]) == pytest.approx((5, 90))
    # cash 1000 + 1000 - 1350 = 650, plus 5 * 90 = 1100: 1000 in, +100 realised
    assert at(b.daily, D4)["nav"] == pytest.approx(1100)


def test_fx_conversion_is_cash_and_foreign_stock_is_marked_in_usd() -> None:
    b = replay(
        journal(
            [
                sub(D1, "lucas", 1000),
                fill(D1, "EUR.USD", 500, 1.10),  # USD 1000 - 550 = 450, EUR +500
                fill(D1, "SAP", 10, 10, currency="EUR"),  # EUR 500 - 100 = 400
            ]
        ),
        MARKET,
    )
    d1, d2, d3 = (at(b.daily, d) for d in (D1, D2, D3))
    assert d1["nav"] == pytest.approx(1000)  # 450 + 400 * 1.10 + 10 * 10 * 1.10
    assert d2["nav"] == pytest.approx(1050)  # 450 + 400 * 1.20 + 100 * 1.20
    assert d2["pnl"] == pytest.approx(50)  # all of it FX: no realised, no unrealised in EUR
    assert d2["unrealised"] == pytest.approx(0)
    assert d3["unrealised"] == pytest.approx(24)  # 10 * (12 - 10) EUR * 1.20
    cash = b.cash.filter(pl.col("date") == D3).select("currency", "balance").rows()
    assert sorted(cash) == [("EUR", pytest.approx(400)), ("USD", pytest.approx(450))]


def test_units_deal_at_the_nav_before_the_subscription() -> None:
    b = replay(
        journal(
            [
                sub(D1, "lucas", 1000),  # first units at 1.0: 1000 units
                fill(D1, "SPY", 10, 100),
                sub(
                    D2, "nick", 1100
                ),  # NAV 1100 cash + 10 * 110 = 2200; less 1100 in, / 1000: 1.10
                fill(D3, "SPY", -10, 120),
            ]
        ),
        MARKET,
    )
    d2 = at(b.daily, D2)
    assert d2["units"] == pytest.approx(2000)  # 1000 + 1100 / 1.10
    assert d2["nav_per_unit"] == pytest.approx(1.10)
    assert d2["ret"] == pytest.approx(0.10)  # 1.10 / 1.0 - 1: the subscription is not a gain
    m = b.members.filter(pl.col("date") == D3).select("member", "value").rows()
    # D3: sold at 120, nav 1100 + 1200 = 2300 over 2000 units: 1.15
    assert m == [("lucas", pytest.approx(1150)), ("nick", pytest.approx(1150))]


def test_transfer_moves_nav_between_books_not_the_fund() -> None:
    b = replay(
        journal(
            [
                sub(D1, "lucas", 1000, book="pool"),
                ev(D2, "transfer", "pool", amount=400, to_book="nick"),
            ]
        ),
        MARKET,
    )
    assert at(b.daily, D2)["pnl"] == pytest.approx(0)
    assert at(b.daily, D2)["flows"] == pytest.approx(0)  # only capital counts at fund level
    pool, nick = at(b.books, D2, book="pool"), at(b.books, D2, book="nick")
    assert (pool["nav"], pool["flows"], pool["pnl"]) == pytest.approx((600, -400, 0))
    assert (nick["nav"], nick["flows"], nick["pnl"]) == pytest.approx((400, 400, 0))


def test_reversal_replaces_a_wrong_fill_and_weekend_lands_on_monday() -> None:
    wrong = fill(D1, "SPY", 100, 100)  # typed 100 instead of 10
    rows = [
        sub(D1, "lucas", 1000),
        wrong,
        ev(D2, "reverse", reverses=wrong["id"], note="typo: 100 for 10"),
        fill(D1, "SPY", 10, 100),
        ev(SAT, "cash", amount=5, note="dividend SPY"),
    ]
    b = replay(journal(rows), MARKET)
    assert at(b.positions, D4, instrument="SPY")["quantity"] == pytest.approx(10)
    assert at(b.books, D5, book="lucas")["income"] == pytest.approx(5)  # Saturday, booked Monday
    assert b.daily["date"].to_list() == [D1, D2, D3, D4, D5]


def test_end_replays_the_past_and_ignores_later_events() -> None:
    j = journal([sub(D1, "lucas", 1000), fill(D1, "SPY", 10, 100), fill(D4, "SPY", -10, 90)])
    b = replay(j, MARKET, end=D2)
    assert b.daily["date"].to_list() == [D1, D2]
    assert at(b.positions, D2, instrument="SPY")["quantity"] == pytest.approx(10)


def test_reconcile_lists_only_the_differences() -> None:
    b = replay(journal([sub(D1, "lucas", 1000), fill(D1, "SPY", 10, 100, fee=1)]), MARKET)
    same = pl.DataFrame(
        {"kind": ["position", "cash"], "key": ["SPY", "USD"], "quantity": [10.0, -1.0]}
    )
    assert reconcile(b, same, D2, nav=1099).is_empty()
    off = pl.DataFrame({"kind": ["position", "cash", "cash"], "key": ["SPY", "USD", "EUR"],
                        "quantity": [10.0, -3.5, 2.0]})  # fmt: skip
    d = reconcile(b, off, D2, nav=1090)
    assert d.select("kind", "key", "diff").rows() == [
        ("cash", "EUR", pytest.approx(-2)),  # the broker has EUR we never booked
        ("cash", "USD", pytest.approx(2.5)),  # a fee we missed
        ("nav", "USD", pytest.approx(9)),
    ]


@pytest.mark.parametrize(
    ("rows", "match"),
    [
        ([{"kind": "buy"}], "unknown kind"),
        ([{"kind": "fill", "instrument": "SPY", "quantity": 1}], "needs price"),
        ([{"kind": "fill", "instrument": "EUR.USD", "quantity": 1, "price": 1.1, "currency": "EUR"}], "priced in USD"),
        ([{"kind": "reverse", "reverses": "nope"}], "unknown id"),
        ([{"kind": "transfer", "amount": 5, "to_book": "lucas"}], "another to_book"),
    ],
)  # fmt: skip
def test_malformed_rows_raise(rows: list[dict], match: str) -> None:
    j = journal(
        [
            {"id": str(k), "date": D1, "book": "lucas", "currency": "USD"} | r
            for k, r in enumerate(rows)
        ]
    )
    with pytest.raises(ValueError, match=match):
        replay(j, MARKET)


def test_inconsistent_books_raise() -> None:
    with pytest.raises(ValueError, match="held in USD"):
        replay(journal([fill(D1, "SPY", 1, 100), fill(D2, "SPY", 1, 100, currency="EUR")]), MARKET)
    with pytest.raises(ValueError, match="redeems more"):
        replay(journal([sub(D1, "lucas", 100), sub(D2, "lucas", -200)]), MARKET)
    with pytest.raises(ValueError, match="no mark for QQQ"):
        replay(journal([fill(D1, "QQQ", 1, 100)]), MARKET)
    with pytest.raises(ValueError, match="no market date"):
        replay(journal([sub(dt.date(2027, 1, 4), "lucas", 100)]), MARKET)
