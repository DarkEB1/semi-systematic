"""quant.fund_entry: the Book page's form, from fields to a checked row to a pull request."""

from __future__ import annotations

import datetime as dt
import shutil
from pathlib import Path

import pytest
from test_fund import HAND, STMT

from quant import fund, fund_entry

D = dt.date(2026, 12, 2)
NOW = dt.datetime(2026, 12, 6, 15, 30, tzinfo=dt.UTC)


def test_fields_become_journal_rows():
    sub = fund_entry.new_row("subscription", day=D, amount=500, member=" eduardo ", now=NOW)
    assert sub == {"id": "m20261206T153000", "date": D, "book": "pool", "note": None,
                   "amount": 500, "currency": "USD", "kind": "capital", "member": "eduardo"}  # fmt: skip
    out = fund_entry.new_row("redemption", day=D, amount=200, member="nick", now=NOW)
    assert (out["kind"], out["amount"]) == ("capital", -200)  # typed positive, stored negative
    tr = fund_entry.new_row("transfer", day=D, amount=100, to_book="nick", now=NOW)
    assert (tr["kind"], tr["book"], tr["to_book"]) == ("transfer", "pool", "nick")
    rev = fund_entry.new_row("reverse", day=D, reverses="3", note="typo", now=NOW)
    assert (rev["kind"], rev["reverses"], "amount" in rev) == ("reverse", "3", False)


@pytest.mark.parametrize(
    ("kind", "kw", "match"),
    [
        ("subscription", {"amount": 500}, "member"),
        ("subscription", {"amount": -5, "member": "x"}, "positive"),
        ("cash", {"amount": -12}, "note"),
        ("buy", {}, "unknown kind"),
    ],
)
def test_bad_fields_are_refused(kind, kw, match):
    with pytest.raises(ValueError, match=match):
        fund_entry.new_row(kind, day=D, **kw)


def test_check_replays_with_the_row(tmp_path):
    path = tmp_path / "journal.csv"
    path.write_text(HAND)
    row = fund_entry.new_row("subscription", day=D, amount=1000, member="eduardo", now=NOW)
    live = fund_entry.check(row, journal_path=path, stmt=STMT)
    assert live.books.members.filter(live.books.members["member"] == "eduardo").height == 1
    assert path.read_text() == HAND  # the journal itself is not touched
    with pytest.raises(ValueError, match="unknown id"):
        fund_entry.check(
            fund_entry.new_row("reverse", day=D, reverses="99"), journal_path=path, stmt=STMT
        )
    with pytest.raises(ValueError, match="redeems more"):
        fund_entry.check(fund_entry.new_row("redemption", day=D, amount=9000, member="nick"),
                         journal_path=path, stmt=STMT)  # fmt: skip


def test_append_round_trips(tmp_path):
    path = tmp_path / "journal.csv"
    shutil.copyfile(fund.JOURNAL, path)
    row = fund_entry.new_row("transfer", day=D, amount=100, to_book="nick", note="seed", now=NOW)
    fund_entry.append(row, path)
    back = fund.read_journal(path).row(0, named=True)
    assert (back["id"], back["date"], back["amount"], back["to_book"]) == (
        row["id"],
        D,
        100,
        "nick",
    )


class FakeRun:
    """git and gh, recorded; ``worktree add`` makes the folder with main's journal in it."""

    def __init__(self) -> None:
        self.calls: list[list[str]] = []

    def __call__(self, cmd, cwd, **_):
        self.calls.append(cmd)
        if cmd[:3] == ["git", "worktree", "add"]:
            (Path(cmd[5]) / "fund").mkdir(parents=True)
            shutil.copyfile(fund.JOURNAL, Path(cmd[5]) / "fund" / "journal.csv")
            self.journal = Path(cmd[5]) / "fund" / "journal.csv"
        if cmd[:2] == ["git", "commit"]:
            self.committed = self.journal.read_text()
        out = "https://github.com/o/r/pull/99" if cmd[0] == "gh" else ""
        return type("Done", (), {"stdout": out})()


def test_propose_opens_a_pull_request_from_main(tmp_path):
    run = FakeRun()
    row = fund_entry.new_row("subscription", day=D, amount=500, member="eduardo", now=NOW)
    assert fund_entry.propose(row, repo=tmp_path, run=run) == "https://github.com/o/r/pull/99"
    steps = [" ".join(c[:3]) for c in run.calls]
    assert steps == ["git fetch origin", "git worktree add", "git add fund/journal.csv",
                     "git commit -m", "git push -u", "gh pr create", "git worktree remove"]  # fmt: skip
    assert run.calls[1][-1] == "origin/main"
    assert "journal/m20261206T153000" in run.calls[1]
    assert run.committed.splitlines()[-1].startswith("m20261206T153000,2026-12-02,pool,capital")
