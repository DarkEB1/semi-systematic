"""replay: the journal, day by day, into positions, cash, NAV, P&L and units (ADR-0016).

For every market date from the first event on, in this order:

1. **Apply** every active event dated on or before the day and not yet applied (an event on a
   weekend lands on the next market date). Cash is kept per currency, as a broker keeps it; a
   conversion (``EUR.USD``) moves two balances; any other fill moves a position with an average
   cost in its currency, and the part of a position it reduces is realised.
2. **Mark** every position at its last observation on or before the day and convert positions and
   cash to the reporting currency at that day's rate (last observation as well).
3. **Record** each book: ``nav``, ``flows`` (capital and transfers), ``pnl = nav - prev_nav -
   flows``, of which ``realised`` (fills that day), the change in ``unrealised`` and the rest
   (``fees``, ``income``, FX on cash). ``ret = pnl / (prev_nav + flows)``.
4. **Issue units**: the day's subscriptions and redemptions deal at the fund's NAV per unit before
   them, ``(nav - capital) / units``; the first ones at ``unit_price``.

Amounts are in the reporting currency unless a column says otherwise.
"""

from __future__ import annotations

import datetime as dt
import math
from collections import defaultdict
from dataclasses import dataclass
from typing import Any

import polars as pl
from backtest import Market

from book.journal import active, fx_pair

EPS = 1e-9


@dataclass(frozen=True)
class Books:
    """What ``replay`` returns.

    ``daily``: the fund per day (``date, nav, flows, pnl, realised, unrealised, fees, income,
    units, nav_per_unit, ret``). ``books``: the same per book (``ret`` time-weighted over flows,
    no units). ``positions``: holdings after each day (``date, book, instrument, currency,
    quantity, avg_cost, mark, value, unrealised``; ``avg_cost`` and ``mark`` in ``currency``).
    ``cash``: balances per currency (``date, book, currency, balance, value``). ``realised``: one
    row per fill that reduced a position. ``members``: units and value per member per day.
    """

    daily: pl.DataFrame
    books: pl.DataFrame
    positions: pl.DataFrame
    cash: pl.DataFrame
    realised: pl.DataFrame
    members: pl.DataFrame
    currency: str


@dataclass
class _Position:
    currency: str
    quantity: float = 0.0
    avg_cost: float = 0.0


def replay(
    journal: pl.DataFrame,
    market: Market,
    *,
    currency: str | None = None,
    end: dt.date | None = None,
    unit_price: float = 1.0,
) -> Books:
    """Replay ``journal`` over ``market`` (marks and FX rates) up to ``end``, reporting in
    ``currency`` (default the market's). Events after ``end`` are left out."""
    events = [e for e in active(journal) if end is None or e["date"] <= end]
    if not events:
        raise ValueError("replay: no active event in the journal")
    first, last = events[0]["date"], events[-1]["date"]
    days = [d for d in market.dates if d >= first and (end is None or d <= end)]
    if not days or last > days[-1]:
        raise ValueError(f"replay: events up to {last} but no market date to apply them on")
    ledger = _Ledger(market, currency or market.currency, unit_price)
    i = 0
    for day in days:
        ledger.open(day)
        while i < len(events) and events[i]["date"] <= day:
            ledger.apply(events[i])
            i += 1
        ledger.close()
    return ledger.books()


class _Ledger:
    """The running state of the books; ``open``, ``apply`` each event, ``close`` once a day."""

    def __init__(self, market: Market, base: str, unit_price: float) -> None:
        self.market, self.base, self.unit_price = market, base, unit_price
        self.cash: dict[tuple[str, str], float] = defaultdict(float)
        self.pos: dict[tuple[str, str], _Position] = {}
        self.units: dict[str, float] = defaultdict(float)
        self.prev_nav: dict[str, float] = {}
        self.prev_fund = {"nav": 0.0, "npu": math.nan}
        self.out: dict[str, list[dict[str, Any]]] = defaultdict(list)

    def open(self, day: dt.date) -> None:
        self.day = day
        self.today: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
        self.capital: dict[str, float] = defaultdict(float)

    def rate(self, ccy: str) -> float:
        r = self.market.rate(ccy, self.base, self.day, asof=True)
        if r is None:
            raise ValueError(f"replay: no {ccy}{self.base} rate on or before {self.day}")
        return r

    def apply(self, e: dict[str, Any]) -> None:
        b, ccy, t = e["book"], e["currency"], self.today[e["book"]]
        if e["kind"] == "fill":
            self._fill(e)
        elif e["kind"] == "cash":
            self.cash[b, ccy] += e["amount"]
            t["income"] += e["amount"] * self.rate(ccy)
        elif e["kind"] == "capital":
            self.cash[b, ccy] += e["amount"]
            t["flows"] += e["amount"] * self.rate(ccy)
            self.capital[e["member"]] += e["amount"] * self.rate(ccy)
        else:  # transfer
            self.cash[b, ccy] -= e["amount"]
            self.cash[e["to_book"], ccy] += e["amount"]
            t["flows"] -= e["amount"] * self.rate(ccy)
            self.today[e["to_book"]]["flows"] += e["amount"] * self.rate(ccy)

    def _fill(self, e: dict[str, Any]) -> None:
        b, ccy, t = e["book"], e["currency"], self.today[e["book"]]
        fee = e["fee"] or 0.0
        self.cash[b, ccy] -= fee
        t["fees"] -= fee * self.rate(ccy)
        pair = fx_pair(e["instrument"])
        if pair:
            self.cash[b, pair[0]] += e["quantity"]
            self.cash[b, pair[1]] -= e["quantity"] * e["price"]
            return
        self.cash[b, ccy] -= e["quantity"] * e["price"]
        r = _move(self.pos, b, e)
        if r is not None:
            t["realised"] += r["pnl"] * self.rate(ccy)
            self.out["realised"].append(
                r | {"date": self.day, "pnl_base": r["pnl"] * self.rate(ccy)}
            )

    def close(self) -> None:
        nav, held, unreal = self._value()
        for b in sorted(set(nav) | set(self.today) | set(self.prev_nav)):
            self._record_book(b, nav[b], held[b], unreal[b])
        self._record_fund(sum(nav.values()), sum(unreal.values()))

    def _value(self) -> tuple[dict[str, float], dict[str, float], dict[str, float]]:
        """NAV, value of positions and unrealised P&L per book; records cash and positions."""
        nav, held, unreal = defaultdict(float), defaultdict(float), defaultdict(float)
        for key in [k for k, p in self.pos.items() if abs(p.quantity) < EPS]:
            del self.pos[key]
        for (b, ccy), bal in sorted(self.cash.items()):
            if abs(bal) > EPS:
                v = bal * self.rate(ccy)
                nav[b] += v
                self.out["cash"].append(
                    {"date": self.day, "book": b, "currency": ccy, "balance": bal, "value": v}
                )
        for (b, inst), p in sorted(self.pos.items()):
            mark, fx = _mark(self.market, inst, self.day), self.rate(p.currency)
            value, u = p.quantity * mark * fx, p.quantity * (mark - p.avg_cost) * fx
            nav[b] += value
            held[b] += value
            unreal[b] += u
            self.out["positions"].append(
                {
                    "date": self.day, "book": b, "instrument": inst, "currency": p.currency,
                    "quantity": p.quantity, "avg_cost": p.avg_cost, "mark": mark,
                    "value": value, "unrealised": u,
                }
            )  # fmt: skip
        return nav, held, unreal

    def _record_book(self, b: str, nav: float, held: float, unreal: float) -> None:
        t = self.today[b]
        prev = self.prev_nav.get(b, 0.0)
        start, pnl = prev + t["flows"], nav - prev - t["flows"]
        self.out["books"].append(
            {
                "date": self.day, "book": b, "nav": nav, "cash": nav - held, "positions": held,
                "flows": t["flows"], "pnl": pnl, "realised": t["realised"], "unrealised": unreal,
                "fees": t["fees"], "income": t["income"],
                "ret": pnl / start if abs(start) > EPS else None,
            }
        )  # fmt: skip
        self.prev_nav[b] = nav

    def _record_fund(self, nav: float, unreal: float) -> None:
        flows = sum(self.capital.values())
        self._issue_units(nav, flows)
        total = sum(self.units.values())
        npu = nav / total if total > EPS else math.nan
        prev = self.prev_fund["npu"]
        days = self.today.values()
        self.out["daily"].append(
            {
                "date": self.day, "nav": nav, "flows": flows,
                "pnl": nav - self.prev_fund["nav"] - flows,
                "realised": sum(t["realised"] for t in days), "unrealised": unreal,
                "fees": sum(t["fees"] for t in days), "income": sum(t["income"] for t in days),
                "units": total, "nav_per_unit": None if math.isnan(npu) else npu,
                "ret": None if math.isnan(prev) or math.isnan(npu) else npu / prev - 1,
            }
        )  # fmt: skip
        self.prev_fund = {"nav": nav, "npu": npu}
        for m, u in sorted(self.units.items()):
            if abs(u) > EPS:
                self.out["members"].append(
                    {
                        "date": self.day,
                        "member": m,
                        "units": u,
                        "value": u * npu,
                        "share": u / total,
                    }
                )

    def _issue_units(self, nav: float, flows: float) -> None:
        """Deal the day's capital at the NAV per unit before it (``unit_price`` for the first)."""
        if not self.capital:
            return
        total = sum(self.units.values())
        price = self.unit_price if total < EPS else (nav - flows) / total
        if price <= 0:
            raise ValueError(f"replay: NAV per unit {price:.4g} on {self.day}; cannot issue units")
        for m, amount in self.capital.items():
            self.units[m] += amount / price
            if self.units[m] < -EPS:
                raise ValueError(f"replay: {m} redeems more units than they hold on {self.day}")

    def books(self) -> Books:
        o = self.out
        return Books(
            daily=_frame(o["daily"], DAILY),
            books=_frame(o["books"], BOOKS),
            positions=_frame(o["positions"], POSITIONS),
            cash=_frame(o["cash"], CASH),
            realised=_frame(o["realised"], REALISED),
            members=_frame(o["members"], MEMBERS),
            currency=self.base,
        )


def _move(pos: dict[tuple[str, str], _Position], book: str, e: dict[str, Any]) -> dict | None:
    """Move the position by the fill; return the realised row when the fill reduces it."""
    key = (book, e["instrument"])
    p = pos.setdefault(key, _Position(e["currency"]))
    if p.currency != e["currency"]:
        raise ValueError(
            f"journal row {e['id']!r}: {e['instrument']} is held in {p.currency}, filled in {e['currency']}"
        )
    q, price = e["quantity"], e["price"]
    realised = None
    if p.quantity * q < 0:  # reduces, closes or flips
        closed = min(abs(q), abs(p.quantity))
        sign = 1.0 if p.quantity > 0 else -1.0
        realised = {
            "id": e["id"], "book": book, "instrument": e["instrument"], "currency": p.currency,
            "quantity": -sign * closed, "price": price, "avg_cost": p.avg_cost,
            "pnl": sign * closed * (price - p.avg_cost),
        }  # fmt: skip
        rest = p.quantity + q
        if abs(rest) < EPS or rest * p.quantity > 0:
            p.quantity = rest  # cost of what is left is unchanged
        else:
            p.quantity, p.avg_cost = rest, price  # flipped: the new side opens at the fill
    else:
        new = p.quantity + q
        p.avg_cost = (p.quantity * p.avg_cost + q * price) / new
        p.quantity = new
    return realised


def _mark(market: Market, instrument: str, day: dt.date) -> float:
    try:
        hist = market.history(instrument, day, lookback=1)
    except KeyError:
        hist = []
    if not hist:
        raise ValueError(f"replay: no mark for {instrument} on or before {day}")
    return hist[-1][1]


def _frame(rows: list[dict[str, Any]], schema: dict[str, Any]) -> pl.DataFrame:
    return pl.DataFrame(rows, schema=schema, orient="row") if rows else pl.DataFrame(schema=schema)


F, S, D = pl.Float64, pl.String, pl.Date
DAILY = {
    "date": D, "nav": F, "flows": F, "pnl": F, "realised": F, "unrealised": F, "fees": F,
    "income": F, "units": F, "nav_per_unit": F, "ret": F,
}  # fmt: skip
BOOKS = {
    "date": D, "book": S, "nav": F, "cash": F, "positions": F, "flows": F, "pnl": F,
    "realised": F, "unrealised": F, "fees": F, "income": F, "ret": F,
}  # fmt: skip
POSITIONS = {
    "date": D, "book": S, "instrument": S, "currency": S, "quantity": F, "avg_cost": F,
    "mark": F, "value": F, "unrealised": F,
}  # fmt: skip
CASH = {"date": D, "book": S, "currency": S, "balance": F, "value": F}
REALISED = {
    "id": S, "book": S, "instrument": S, "currency": S, "quantity": F, "price": F,
    "avg_cost": F, "pnl": F, "date": D, "pnl_base": F,
}  # fmt: skip
MEMBERS = {"date": D, "member": S, "units": F, "value": F, "share": F}
