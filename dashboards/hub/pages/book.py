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


# --- the form: one row for fund/journal.csv, proposed as a pull request ------------------------


def entry_form(mo: Any) -> Any:
    """The fields of a journal row; a field the kind does not use is ignored."""
    import datetime as dt

    from quant import fund_entry

    kinds = mo.ui.dropdown(options=list(fund_entry.KINDS), value="subscription", label="kind")
    return (
        mo.md(
            "### Add to the journal\n\n"
            "Only what IB cannot know: members' money, cash given to a book, a correction. "
            "Trades come from IB (type the book's name in the order reference).\n\n"
            "{kind} {day} {amount} {currency}\n\n{member} {book} {to_book} {reverses}\n\n{note}"
        )
        .batch(
            kind=kinds,
            day=mo.ui.date(value=dt.date.today().isoformat(), label="date"),
            amount=mo.ui.number(start=-1e9, stop=1e9, value=0, label="amount (positive)"),
            currency=mo.ui.dropdown(options=["USD", "EUR", "GBP"], value="USD", label="currency"),
            member=mo.ui.text(label="member (subscription, redemption)"),
            book=mo.ui.text(value="pool", label="book"),
            to_book=mo.ui.text(label="to book (transfer)"),
            reverses=mo.ui.text(label="id to cancel (reverse)"),
            note=mo.ui.text(label="note", full_width=True),
        )
        .form(submit_button_label="Check", clear_on_submit=False)
    )


def check_entry(mo: Any, value: dict | None) -> tuple[Any, dict | None]:
    """What the checked row would change, or why it is refused. Returns the row if it passed."""
    if not value:
        return mo.md(""), None
    from quant import fund_entry

    try:
        row = fund_entry.new_row(
            value["kind"], day=value["day"], amount=float(value["amount"] or 0),
            currency=value["currency"], member=value["member"], book=value["book"],
            to_book=value["to_book"], reverses=value["reverses"], note=value["note"],
        )  # fmt: skip
        live = fund_entry.check(row)
    except Exception as e:  # noqa: BLE001 - the reason is the answer
        return mo.callout(mo.md(f"Refused: `{str(e).splitlines()[0]}`"), kind="danger"), None
    lines = [f"**{fund_entry.summary(row)}** passes the journal's checks."]
    if live.books is not None:
        last = live.books.daily.row(-1, named=True)
        lines.append(f"With it, on {live.day}: NAV {last['nav']:,.2f}, units {last['units']:,.2f}.")
    lines.append("Open the pull request below; another member approves it once checked against IB.")
    return mo.callout(mo.md("\n\n".join(lines)), kind="success"), row


def send_entry(mo: Any, row: dict | None) -> Any:
    if row is None:
        return mo.md("_Check a row first._")
    from quant import fund_entry

    try:
        url = fund_entry.propose(row)
    except Exception as e:  # noqa: BLE001 - git or gh output, without a traceback
        msg = getattr(e, "stderr", None) or str(e)
        hint = " Is `GH_TOKEN` set in `.env` (see `.env.example`)?" if "gh" in str(msg) else ""
        last = str(msg).strip().splitlines()[-1]
        return mo.callout(mo.md(f"Not sent: `{last}`.{hint}"), kind="danger")
    return mo.callout(mo.md(f"Pull request opened: {url}"), kind="success")


def journal_table(mo: Any) -> Any:
    from quant import fund

    j = fund.read_journal()
    if j.is_empty():
        return mo.md("_The hand journal is empty._")
    keep = [c for c in j.columns if j[c].null_count() < j.height]
    return mo.vstack(
        [mo.md("### Hand journal"), mo.ui.table(j.select(keep).to_dicts(), selection=None)]
    )
