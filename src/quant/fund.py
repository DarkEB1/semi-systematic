"""The fund's live books: the hand journal plus the Interactive Brokers statement, replayed by
``tools/book`` and reconciled against the same statement (ADR-0016). Read by the hub's Book page.

Two inputs, nothing else:

- ``fund/journal.csv`` (columns ``book.SCHEMA``), typed by hand: what IB cannot know. Members'
  capital (``capital``), cash moved between books (``transfer``), and corrections (``reverse``).
- ``raw/ibkr/statement_daily`` (``quant.ingest.ibkr``): fills, dividends, fees and interest become
  journal events (ids ``ib:<section>:<IB id>``); IB's marks and FX rates are the market; IB's
  positions, cash and NAV are what we reconcile against.

A fill goes to the book named in the order's reference (type the pod's name in the order ticket);
a fill with no known book goes to ``unassigned``, and dividends, interest and fees to ``pool``.
IB deposits and withdrawals are not booked from IB: the matching ``capital`` row of the journal
says whose money it is, and reconciliation shows any deposit the journal is missing.
"""

from __future__ import annotations

import datetime as dt
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import polars as pl
from backtest import Market
from book import SCHEMA, Books, journal, reconcile, replay

from quant import data
from quant.ingest import ibkr

JOURNAL = data.REPO_ROOT / "fund" / "journal.csv"
UNASSIGNED, POOL = "unassigned", "pool"
CAPITAL_TYPES = {"Deposits/Withdrawals", "Deposits & Withdrawals"}


def read_journal(path: Path = JOURNAL) -> pl.DataFrame:
    """The hand journal; an empty table when the file has only its header."""
    raw = pl.read_csv(path, infer_schema=False)
    casts = [
        pl.col(c).str.to_date() if t == pl.Date else pl.col(c).cast(t)
        for c, t in SCHEMA.items()
        if c in raw.columns
    ]
    return journal([]).vstack(journal(raw.with_columns(casts).to_dicts()))


def _frame(table: Any) -> pl.DataFrame:
    df = pl.from_arrow(table)
    assert isinstance(df, pl.DataFrame)
    return df


def statement(*, client: Any = None, cfg: data.Settings | None = None) -> pl.DataFrame:
    """Every stored IB row, the latest ingest of each (date, section, row_id)."""
    prefix = f"{data.RAW}{ibkr.SOURCE}/{ibkr.DATASETS[0]}/"
    parts = [
        _frame(data.read_parquet(o["Key"], client=client, cfg=cfg))
        for o in data.list_keys(prefix, client=client, cfg=cfg)
        if o["Key"].endswith(".parquet")
    ]
    rows = pl.concat([_frame(ibkr.SCHEMA.empty_table()), *parts], how="diagonal_relaxed")
    return rows.sort("ingested_at").unique(list(ibkr.KEY), keep="last").sort("date", "section")


def base_currency(stmt: pl.DataFrame) -> str:
    navs = stmt.filter(pl.col("section") == "nav")["currency"].drop_nulls()
    return navs[0] if len(navs) else "USD"


def events(stmt: pl.DataFrame, books: set[str]) -> list[dict[str, Any]]:
    """IB fills and cash transactions as journal rows."""
    out: list[dict[str, Any]] = []
    for t in stmt.filter(pl.col("section") == "trade").iter_rows(named=True):
        same = t["fee_currency"] in (None, t["currency"])
        out.append(
            {"id": f"ib:trade:{t['row_id']}", "date": t["date"], "kind": "fill",
             "book": t["order_ref"] if t["order_ref"] in books else UNASSIGNED,
             "instrument": t["symbol"], "quantity": t["quantity"], "price": t["price"],
             "currency": t["currency"], "fee": t["fee"] if same else 0.0}
        )  # fmt: skip
        if not same and t["fee"]:
            out.append(
                {"id": f"ib:fee:{t['row_id']}", "date": t["date"], "kind": "cash", "book": out[-1]["book"],
                 "amount": -t["fee"], "currency": t["fee_currency"], "note": "IB commission"}
            )  # fmt: skip
    for c in stmt.filter(pl.col("section") == "cash").iter_rows(named=True):
        if c["type"] in CAPITAL_TYPES:
            continue
        out.append(
            {"id": f"ib:cash:{c['row_id']}", "date": c["date"], "kind": "cash", "book": POOL,
             "amount": c["amount"], "currency": c["currency"],
             "note": f"{c['type']}: {c['description'] or ''}".strip()}
        )  # fmt: skip
    return out


def market(stmt: pl.DataFrame) -> Market:
    """IB's marks (open positions, else the day's fill price), its FX rates to the base currency,
    and every NAV date as the calendar."""
    base = base_currency(stmt)
    prices: dict[str, dict[dt.date, float]] = {}
    for section in ("trade", "position"):  # a position's mark overrides a fill price that day
        rows = stmt.filter((pl.col("section") == section) & (pl.col("asset") != "CASH"))
        for d, s, p in rows.select("date", "symbol", "price").iter_rows():
            prices.setdefault(s, {})[d] = p
    rates = stmt.filter((pl.col("section") == "rate") & (pl.col("currency") == base))
    for d, s, p in rates.select("date", "symbol", "price").iter_rows():
        if s != base:
            prices.setdefault(f"{s}{base}", {})[d] = p
    calendar = stmt.filter(pl.col("section") == "nav")["date"]
    prices[f"{base}{base}"] = dict.fromkeys(calendar, 1.0)
    return Market(prices, currency=base)


def broker(stmt: pl.DataFrame, day: dt.date) -> tuple[pl.DataFrame, float | None]:
    """IB's positions and cash on ``day`` as a ``reconcile`` statement, and its NAV."""
    rows = stmt.filter(pl.col("date") == day)
    pos = rows.filter((pl.col("section") == "position") & (pl.col("asset") != "CASH"))
    cash = rows.filter(pl.col("section") == "balance")
    table = pl.concat(
        [
            pos.select(kind=pl.lit("position"), key="symbol", quantity="quantity"),
            cash.select(kind=pl.lit("cash"), key="currency", quantity="amount"),
        ]
    )
    nav = rows.filter(pl.col("section") == "nav")["amount"]
    return table, (float(nav[0]) if len(nav) else None)


@dataclass
class Live:
    """What the Book page shows. ``books`` is ``None`` until there is something to replay."""

    journal_rows: int
    ib_rows: int
    books: Books | None = None
    day: dt.date | None = None
    diff: pl.DataFrame | None = None
    note: str = ""


def load(*, journal_path: Path = JOURNAL, stmt: pl.DataFrame | None = None) -> Live:
    """Replay the hand journal and the IB events over IB's marks, and reconcile the last day."""
    hand = read_journal(journal_path)
    stmt = statement() if stmt is None else stmt
    live = Live(journal_rows=hand.height, ib_rows=stmt.height)
    if stmt.filter(pl.col("section") == "nav").is_empty():
        live.note = "No IB statement yet: set IB_FLEX_TOKEN and IB_FLEX_QUERY_ID (ADR-0016)."
        return live
    books = set(hand["book"].drop_nulls()) | set(hand["to_book"].drop_nulls())
    j = pl.concat([hand, journal(events(stmt, books))])
    if j.is_empty():
        live.note = "IB statement found, but no trade, cash or capital to book yet."
        return live
    live.books = replay(j, market(stmt), currency=base_currency(stmt))
    live.day = live.books.daily["date"].max()
    statement_day, nav = broker(stmt, live.day)
    live.diff = reconcile(live.books, statement_day, live.day, nav=nav)
    return live
