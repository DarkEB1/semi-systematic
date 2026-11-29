"""reconcile: our books against a broker statement, on one day (ADR-0016).

The statement is a table ``kind | key | quantity``: ``kind`` is ``position`` (``key`` an
instrument, ``quantity`` the units held) or ``cash`` (``key`` a currency, ``quantity`` the
balance), for the whole account, every book together. The figures are official only when the
result is empty.
"""

from __future__ import annotations

import datetime as dt

import polars as pl

from book.replay import Books


def reconcile(
    books: Books,
    statement: pl.DataFrame,
    day: dt.date,
    *,
    nav: float | None = None,
    tolerance: float = 0.01,
) -> pl.DataFrame:
    """Every line where ours and the broker's differ by more than ``tolerance``
    (``kind | key | ours | broker | diff``, ``diff = ours - broker``), including a line either side
    lacks. ``nav``, the broker's NAV in the reporting currency, adds a ``nav`` line."""
    if day not in set(books.daily["date"]):
        raise ValueError(f"reconcile: {day} is not a day of the books")
    pos = (
        books.positions.filter(pl.col("date") == day)
        .group_by(key="instrument")
        .agg(ours=pl.col("quantity").sum())
        .with_columns(kind=pl.lit("position"))
    )
    cash = (
        books.cash.filter(pl.col("date") == day)
        .group_by(key="currency")
        .agg(ours=pl.col("balance").sum())
        .with_columns(kind=pl.lit("cash"))
    )
    ours = pl.concat([pos, cash]).select("kind", "key", "ours")
    theirs = statement.select("kind", "key", broker=pl.col("quantity").cast(pl.Float64))
    if nav is not None:
        fund = books.daily.filter(pl.col("date") == day)["nav"].item()
        ours = pl.concat(
            [ours, pl.DataFrame({"kind": ["nav"], "key": [books.currency], "ours": [float(fund)]})]
        )
        theirs = pl.concat(
            [
                theirs,
                pl.DataFrame({"kind": ["nav"], "key": [books.currency], "broker": [float(nav)]}),
            ]
        )
    both = ours.join(theirs, on=["kind", "key"], how="full", coalesce=True)
    diff = pl.col("ours").fill_null(0.0) - pl.col("broker").fill_null(0.0)
    return both.with_columns(diff=diff).filter(pl.col("diff").abs() > tolerance).sort("kind", "key")
