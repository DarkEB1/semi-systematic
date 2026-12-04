"""quant.ingest.ibkr with tests/fixtures/ibkr_sample.xml (an Activity Flex statement, no network)."""

from __future__ import annotations

import datetime as dt
import xml.etree.ElementTree as ET
from pathlib import Path

import pytest

from quant import data
from quant.ingest import ibkr

XML = (Path(__file__).parent / "fixtures" / "ibkr_sample.xml").read_text()
STAMP = dt.datetime(2026, 12, 3, 2, 0, tzinfo=dt.UTC)


def test_normalise_one_row_per_item():
    t = ibkr.normalise(ET.fromstring(XML), ingested_at=STAMP)
    assert t.schema.equals(ibkr.SCHEMA)
    counts = {s: t["section"].to_pylist().count(s) for s in set(t["section"].to_pylist())}
    assert counts == {"trade": 4, "cash": 2, "position": 3, "balance": 2, "nav": 2, "rate": 3}
    row = [r for r in t.to_pylist() if r["row_id"] == "101"][0]
    assert (row["date"], row["quantity"], row["price"], row["fee"], row["order_ref"]) == (
        dt.date(2026, 12, 1), 4.0, 600.0, 1.0, "lucas")  # fmt: skip
    qqq = [r for r in t.to_pylist() if r["row_id"] == "104"][0]
    assert qqq["order_ref"] is None  # an empty reference is no reference


def test_no_credentials_fetches_nothing(monkeypatch, capsys):
    monkeypatch.delenv("IB_FLEX_TOKEN", raising=False)
    monkeypatch.setenv("IB_FLEX_QUERY_ID", "123")
    monkeypatch.setattr(ibkr, "fetch", lambda *a: pytest.fail("fetched without a token"))
    assert ibkr.run() == []
    assert "nothing fetched" in capsys.readouterr().err


def test_a_later_run_keeps_the_stored_positions(s3, ingest_cfg, monkeypatch):
    monkeypatch.setenv("IB_FLEX_TOKEN", "t")
    monkeypatch.setenv("IB_FLEX_QUERY_ID", "q")
    monkeypatch.setattr(data, "settings", lambda **k: ingest_cfg)
    monkeypatch.setattr(ibkr, "fetch", lambda *a: ET.fromstring(XML))
    keys = ibkr.run(client=s3)
    assert keys == ["raw/ibkr/statement_daily/year=2026/month=12/data.parquet"]
    later = XML.replace('reportDate="20261202" position', 'reportDate="20261203" position')
    monkeypatch.setattr(ibkr, "fetch", lambda *a: ET.fromstring(later))
    ibkr.run(client=s3)
    t = data.read_parquet(keys[0], client=s3, cfg=ingest_cfg)
    days = sorted({r["date"] for r in t.to_pylist() if r["section"] == "position"})
    assert days == [dt.date(2026, 12, 2), dt.date(2026, 12, 3)]  # the 2nd kept, the 3rd added
    assert len([r for r in t.to_pylist() if r["section"] == "trade"]) == 4  # not duplicated
