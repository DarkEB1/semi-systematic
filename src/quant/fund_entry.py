"""Adding a row to the hand journal ``fund/journal.csv`` (ADR-0016), for the hub's Book page.

A row is never written straight to the working tree: ``propose`` appends it on a fresh branch
from ``origin/main`` (in a temporary git worktree, so the checkout you work in is not touched),
commits, pushes and opens a pull request that another member approves. ``check`` replays the
journal with the row first, so a malformed row or a redemption of more units than a member holds
is refused before anything is sent.
"""

from __future__ import annotations

import csv
import datetime as dt
import shutil
import subprocess
import tempfile
from collections.abc import Callable
from pathlib import Path
from typing import Any

from book import SCHEMA, active

from quant import data, fund

KINDS = {
    "subscription": "a member's money arrives in the IB account",
    "redemption": "money leaves the account for a member",
    "transfer": "cash given to, or taken back from, a book",
    "cash": "a cost or income IB does not show",
    "reverse": "cancel a wrong row (then add the right one)",
}
Runner = Callable[..., Any]


def new_row(
    kind: str,
    *,
    day: dt.date,
    amount: float = 0.0,
    currency: str = "USD",
    member: str = "",
    book: str = fund.POOL,
    to_book: str = "",
    reverses: str = "",
    note: str = "",
    now: dt.datetime | None = None,
) -> dict[str, Any]:
    """A journal row from the form's fields. ``amount`` is typed positive; a redemption negates it.
    The id is the time it was made, so two pending pull requests never share one."""
    if kind not in KINDS:
        raise ValueError(f"unknown kind {kind!r}, expected one of {list(KINDS)}")
    stamp = (now or dt.datetime.now(dt.UTC)).strftime("m%Y%m%dT%H%M%S")
    row: dict[str, Any] = {"id": stamp, "date": day, "book": book.strip() or fund.POOL,
                           "note": note.strip() or None}  # fmt: skip
    if kind in ("subscription", "redemption", "transfer", "cash"):
        if amount <= 0 and kind != "cash":
            raise ValueError("the amount is typed positive")
        if kind == "cash" and amount == 0:
            raise ValueError("a cash row needs an amount")
        row |= {"amount": -amount if kind == "redemption" else amount, "currency": currency}
    if kind in ("subscription", "redemption"):
        if not member.strip():
            raise ValueError("whose money? fill in the member")
        row |= {"kind": "capital", "member": member.strip()}
    elif kind == "transfer":
        row |= {"kind": "transfer", "to_book": to_book.strip()}
    elif kind == "cash":
        if not note.strip():
            raise ValueError("say what the cash is in the note")
        row |= {"kind": "cash"}
    else:
        row |= {"kind": "reverse", "reverses": reverses.strip()}
    return row


def append(row: dict[str, Any], path: Path) -> None:
    """Append ``row`` to the CSV at ``path`` in ``book.SCHEMA`` column order."""
    cells = ["" if row.get(c) is None else str(row[c]) for c in SCHEMA]
    with path.open("a", encoding="utf-8", newline="") as f:
        csv.writer(f, lineterminator="\n").writerow(cells)


def check(row: dict[str, Any], *, journal_path: Path = fund.JOURNAL, stmt: Any = None) -> fund.Live:
    """The books as they would be with ``row``. Raises if the row is malformed, reverses an unknown
    id, or (once there is an IB statement to replay) redeems more units than the member holds."""
    with tempfile.TemporaryDirectory() as tmp:
        trial = Path(tmp) / "journal.csv"
        shutil.copyfile(journal_path, trial)
        append(row, trial)
        active(fund.read_journal(trial))  # the journal's own checks, IB or not
        return fund.load(journal_path=trial, stmt=stmt)


def summary(row: dict[str, Any]) -> str:
    """One line for the commit and the pull request title."""
    who = row.get("member") or row.get("to_book") or row.get("reverses") or row["book"]
    amount = f" {row['amount']:,.2f} {row['currency']}" if row.get("amount") is not None else ""
    return f"journal: {row['kind']} {who}{amount} on {row['date']}"


def propose(
    row: dict[str, Any], *, repo: Path = data.REPO_ROOT, run: Runner = subprocess.run
) -> str:
    """Open a pull request that appends ``row`` to ``fund/journal.csv`` on ``main``; returns its
    URL. Works in a temporary worktree, removed afterwards whatever happens."""

    def sh(*cmd: str, cwd: Path = repo) -> str:
        return str(
            run(list(cmd), cwd=cwd, check=True, capture_output=True, text=True).stdout
        ).strip()

    branch, title = f"journal/{row['id']}", summary(row)
    tmp = Path(tempfile.mkdtemp(prefix="journal-")) / "wt"
    sh("git", "fetch", "origin", "main")
    sh("git", "worktree", "add", "-b", branch, str(tmp), "origin/main")
    try:
        path = tmp / "fund" / "journal.csv"
        if not path.exists():
            raise FileNotFoundError("fund/journal.csv is not on main yet (merge PR #36 first)")
        append(row, path)
        sh("git", "add", "fund/journal.csv", cwd=tmp)
        sh("git", "commit", "-m", title, cwd=tmp)
        sh("git", "push", "-u", "origin", branch, cwd=tmp)
        body = (
            f"Appends one row to `fund/journal.csv` from the hub's Book page:\n\n`{row}`\n\n"
            "Before approving, another member checks it against the IB account "
            "(the deposit, withdrawal or transfer it records). ADR-0016."
        )
        return sh("gh", "pr", "create", "--base", "main", "--head", branch,
                  "--title", title, "--body", body, cwd=tmp)  # fmt: skip
    finally:
        sh("git", "worktree", "remove", "--force", str(tmp))
