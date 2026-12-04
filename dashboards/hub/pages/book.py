"""Book page: the fund's live books (ADR-0016) from ``quant.fund``: the hand journal
``fund/journal.csv`` replayed with the IB statement, and the reconciliation against IB.
Nothing is cached and nothing is made up: with no data the page says what is missing."""

from __future__ import annotations

from typing import Any


def rows() -> dict[str, Any]:
    from quant import fund

    live = fund.load()
    b = live.books
    if b is None:
        return {"note": live.note, "journal_rows": live.journal_rows, "ib_rows": live.ib_rows}
    on = live.day
    return {
        "day": on,
        "fund": b.daily.to_dicts(),
        "books": b.books.filter(b.books["date"] == on).drop("date").to_dicts(),
        "positions": b.positions.filter(b.positions["date"] == on).drop("date").to_dicts(),
        "cash": b.cash.filter(b.cash["date"] == on).drop("date").to_dicts(),
        "members": b.members.filter(b.members["date"] == on).drop("date").to_dicts(),
        "realised": b.realised.to_dicts(),
        "diff": live.diff.to_dicts() if live.diff is not None else [],
    }


def render(mo: Any, filters: dict) -> Any:
    try:
        data = rows()
    except Exception as e:  # noqa: BLE001 - show the reason instead of a traceback
        return mo.callout(
            mo.md(f"Could not build the books: `{str(e).splitlines()[0]}`"), kind="danger"
        )
    if "note" in data:
        return mo.callout(
            mo.md(
                f"**No books yet.** {data['note']}\n\n"
                f"Hand journal `fund/journal.csv`: {data['journal_rows']} row(s). "
                f"IB statement in the bucket: {data['ib_rows']} row(s)."
            ),
            kind="info",
        )
    last = data["fund"][-1]
    stats = mo.hstack(
        [
            mo.stat(f"{last['nav']:,.2f}", label="NAV", caption=str(data["day"])),
            mo.stat(f"{last['nav_per_unit']:.4f}", label="NAV per unit"),
            mo.stat(f"{last['pnl']:,.2f}", label="P&L on the day"),
            mo.stat(f"{last['unrealised']:,.2f}", label="unrealised"),
        ]
    )
    diff = data["diff"]
    check = (
        mo.callout(mo.md("Reconciled with IB: no difference."), kind="success")
        if not diff
        else mo.vstack(
            [
                mo.callout(
                    mo.md(f"**{len(diff)} difference(s) with IB**: the figures are not official."),
                    kind="warn",
                ),
                mo.ui.table(diff, selection=None),
            ]
        )
    )

    def section(title: str, key: str) -> list[Any]:
        return [mo.md(f"### {title}"), mo.ui.table(data[key], selection=None)] if data[key] else []

    return mo.vstack(
        [
            stats,
            check,
            *section("Books", "books"),
            *section("Positions", "positions"),
            *section("Cash", "cash"),
            *section("Members", "members"),
            *section("Realised", "realised"),
            *section("Fund, day by day", "fund"),
        ]
    )
