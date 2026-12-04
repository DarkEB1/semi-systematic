"""quant.fund: the hand journal plus tests/fixtures/ibkr_sample.xml, by hand.

The statement: lucas buys 4 SPY at 600 (fee 1), nick converts 2000 EUR at 1.05 (fee 2) and buys
10 SAP at 198 EUR (fee 1 EUR), an order with no reference buys 1 QQQ at 500 (fee 1), SAP pays a
5 EUR dividend. IB's NAV: 9997 on the 1st, 10086.44 on the 2nd."""

from __future__ import annotations

import datetime as dt
import xml.etree.ElementTree as ET
from pathlib import Path

import polars as pl
import pytest

from quant import fund
from quant.ingest import ibkr

HERE = Path(__file__).parent
STMT = pl.from_arrow(
    ibkr.normalise(ET.fromstring((HERE / "fixtures" / "ibkr_sample.xml").read_text()))
)
D1, D2 = dt.date(2026, 12, 1), dt.date(2026, 12, 2)
HAND = """id,date,book,kind,instrument,quantity,price,currency,amount,fee,member,to_book,reverses,note
1,2026-12-01,pool,capital,,,,USD,5000,,lucas,,,
2,2026-12-01,pool,capital,,,,USD,5000,,nick,,,
3,2026-12-01,pool,transfer,,,,USD,3000,,,lucas,,
4,2026-12-01,pool,transfer,,,,USD,3000,,,nick,,
"""


def write(tmp_path: Path, text: str) -> Path:
    p = tmp_path / "journal.csv"
    p.write_text(text)
    return p


def test_the_tracked_journal_is_empty_and_readable():
    assert fund.read_journal().is_empty()


def test_nothing_to_show_says_what_is_missing(tmp_path):
    live = fund.load(journal_path=fund.JOURNAL, stmt=STMT.clear())
    assert live.books is None and "IB_FLEX_TOKEN" in live.note


def test_journal_and_ib_replay_to_ibs_nav_and_reconcile(tmp_path):
    live = fund.load(journal_path=write(tmp_path, HAND), stmt=STMT)
    b = live.books
    assert live.day == D2
    # 1st: USD 10000 - 2401 - 2102 = 5497, EUR 2000 * 1.05, SPY 4 * 600 (no mark yet: fill price)
    assert b.daily.filter(pl.col("date") == D1)["nav"][0] == pytest.approx(9997)
    # 2nd: USD 4996, EUR 24 * 1.06, SPY 4 * 610, SAP 10 * 200 * 1.06, QQQ 505
    assert b.daily.filter(pl.col("date") == D2)["nav"][0] == pytest.approx(10086.44)
    assert live.diff.is_empty()  # we agree with IB on positions, cash and NAV
    on = b.books.filter(pl.col("date") == D2)
    navs = dict(on.select("book", "nav").iter_rows())
    assert navs["lucas"] == pytest.approx(3000 - 2401 + 2440)
    assert navs["unassigned"] == pytest.approx(-501 + 505)  # no order reference
    assert navs["pool"] == pytest.approx(4000 + 5 * 1.06)  # the dividend
    assert b.members.filter(pl.col("date") == D2)["units"].sum() == pytest.approx(10000)


def test_a_missing_deposit_shows_in_the_reconciliation(tmp_path):
    only_lucas = "\n".join(HAND.splitlines()[:2] + HAND.splitlines()[3:4]) + "\n"
    live = fund.load(journal_path=write(tmp_path, only_lucas), stmt=STMT)
    assert live.diff.filter(pl.col("kind") == "cash")["diff"].to_list() == [pytest.approx(-5000)]
