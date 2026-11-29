"""The journal: one append-only table of everything that moves the fund's money (ADR-0016).

Every row has an ``id``, a ``date``, a ``book`` (a pod, or ``pool``) and a ``kind``:

- ``fill``: ``instrument``, signed ``quantity``, ``price`` and ``fee`` in ``currency``. An
  instrument written ``BBB.QQQ`` (``EUR.USD``) is a currency conversion: ``quantity`` units of
  BBB bought at ``price`` QQQ each, so ``currency`` must be QQQ. Anything else is a position.
- ``cash``: a signed ``amount`` in ``currency`` (dividend, interest, fee, borrow, tax; say which
  in ``note``).
- ``capital``: ``member`` subscribes (``amount`` > 0) or redeems (< 0) into ``book``.
- ``transfer``: ``amount`` > 0 of ``currency`` moves from ``book`` to ``to_book``.
- ``reverse``: cancels the event whose id is in ``reverses``. A mistake is never edited: it is
  reversed and the correct event is appended.
"""

from __future__ import annotations

import datetime as dt
import re
from collections.abc import Iterable, Mapping
from typing import Any

import polars as pl

SCHEMA: dict[str, Any] = {
    "id": pl.String,
    "date": pl.Date,
    "book": pl.String,
    "kind": pl.String,
    "instrument": pl.String,
    "quantity": pl.Float64,
    "price": pl.Float64,
    "currency": pl.String,
    "amount": pl.Float64,
    "fee": pl.Float64,
    "member": pl.String,
    "to_book": pl.String,
    "reverses": pl.String,
    "note": pl.String,
}
KINDS = ("fill", "cash", "capital", "transfer", "reverse")
REQUIRED = {
    "fill": ("instrument", "quantity", "price", "currency"),
    "cash": ("amount", "currency"),
    "capital": ("member", "amount", "currency"),
    "transfer": ("amount", "currency", "to_book"),
    "reverse": ("reverses",),
}
FX = re.compile(r"^([A-Z]{3})\.([A-Z]{3})$")


def journal(rows: Iterable[Mapping[str, Any]]) -> pl.DataFrame:
    """A journal table from plain rows; a column a row leaves out is null."""
    return pl.DataFrame([dict(r) for r in rows], schema=SCHEMA)


def fx_pair(instrument: str) -> tuple[str, str] | None:
    """``("EUR", "USD")`` for ``EUR.USD``; ``None`` for an instrument that is not a conversion."""
    m = FX.match(instrument)
    return (m[1], m[2]) if m else None


def active(table: pl.DataFrame) -> list[dict[str, Any]]:
    """The events that count, oldest first (journal order within a day), once every row is checked
    and every reversed event and reversal is dropped. Raises on the first malformed row."""
    missing = set(SCHEMA) - set(table.columns)
    if missing:
        raise ValueError(f"journal: missing columns {sorted(missing)}")
    rows = table.select(list(SCHEMA)).to_dicts()
    ids: dict[str, dict[str, Any]] = {}
    for r in rows:
        _check(r)
        if r["id"] in ids:
            raise ValueError(f"journal: duplicate id {r['id']!r}")
        ids[r["id"]] = r
    reversed_ids: set[str] = set()
    for r in rows:
        if r["kind"] != "reverse":
            continue
        target = ids.get(r["reverses"])
        if target is None:
            raise ValueError(f"journal: {r['id']!r} reverses unknown id {r['reverses']!r}")
        if target["kind"] == "reverse":
            raise ValueError(f"journal: {r['id']!r} reverses a reversal; append the event again")
        if r["reverses"] in reversed_ids:
            raise ValueError(f"journal: {r['reverses']!r} is reversed twice")
        reversed_ids.add(r["reverses"])
    keep = [r for r in rows if r["kind"] != "reverse" and r["id"] not in reversed_ids]
    return sorted(keep, key=lambda r: r["date"])  # stable: journal order within a day


def _check(r: dict[str, Any]) -> None:
    where = f"journal row {r.get('id')!r}"
    for col in ("id", "date", "book", "kind"):
        if r[col] is None:
            raise ValueError(f"{where}: no {col}")
    if not isinstance(r["date"], dt.date):
        raise ValueError(f"{where}: date is not a date")
    if r["kind"] not in KINDS:
        raise ValueError(f"{where}: unknown kind {r['kind']!r}, expected one of {KINDS}")
    for col in REQUIRED[r["kind"]]:
        if r[col] is None:
            raise ValueError(f"{where}: a {r['kind']} needs {col}")
    if r["kind"] == "fill":
        if r["quantity"] == 0 or r["price"] <= 0 or (r["fee"] or 0) < 0:
            raise ValueError(f"{where}: a fill needs quantity != 0, price > 0 and fee >= 0")
        pair = fx_pair(r["instrument"])
        if pair and pair[1] != r["currency"]:
            raise ValueError(
                f"{where}: {r['instrument']} is priced in {pair[1]}, not {r['currency']}"
            )
    if r["kind"] == "capital" and r["amount"] == 0:
        raise ValueError(f"{where}: a capital movement needs amount != 0")
    if r["kind"] == "transfer" and (r["amount"] <= 0 or r["to_book"] == r["book"]):
        raise ValueError(f"{where}: a transfer needs amount > 0 and another to_book")
