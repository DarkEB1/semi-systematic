"""Source ``ibkr``: the fund's Interactive Brokers account statement, one row per trade, cash
transaction, open position, cash balance, NAV and FX rate per day (ADR-0016).

Flex Web Service, free: ``IB_FLEX_TOKEN`` (read-only token) and ``IB_FLEX_QUERY_ID`` (an Activity
Flex Query with the sections Trades, Cash Transactions, Open Positions, Cash Report, Net Asset Value
in Base and Conversion Rates, dates as ``yyyyMMdd``). Until both are set, ``run`` writes nothing and
says so, so the nightly workflow stays green before the account exists.

Open positions and cash balances come only as of the statement's last day, so each run adds that
day to the stored month instead of replacing it: rows already stored for other keys are kept.
"""

from __future__ import annotations

import datetime as dt
import os
import sys
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET  # noqa: S405 - the XML comes from IB over https
from typing import Any

import pyarrow as pa

from quant import data
from quant.ingest import _base

SOURCE = "ibkr"
DATASETS = ("statement_daily",)
CADENCE = "daily"
ENDPOINT = "https://ndcdyn.interactivebrokers.com/AccountManagement/FlexWebService/SendRequest"
HEADERS = {"User-Agent": "semi-systematic ingest"}
KEY = ("date", "section", "row_id")  # one stored row per key; a later run replaces it

SCHEMA = pa.schema(
    [
        pa.field("date", pa.date32()),
        pa.field("account", pa.string()),
        pa.field("section", pa.string()),  # trade | cash | position | balance | nav | rate
        pa.field("row_id", pa.string()),
        pa.field("symbol", pa.string()),
        pa.field("asset", pa.string()),
        pa.field("currency", pa.string()),
        pa.field("quantity", pa.float64()),
        pa.field("price", pa.float64()),
        pa.field("amount", pa.float64()),
        pa.field("fee", pa.float64()),
        pa.field("fee_currency", pa.string()),
        pa.field("order_ref", pa.string()),
        pa.field("type", pa.string()),
        pa.field("description", pa.string()),
        pa.field("source", pa.string()),
        pa.field("ingested_at", pa.timestamp("us", tz="UTC")),
    ]
)


def credentials() -> tuple[str, str] | None:
    """``(token, query_id)``, or ``None`` while either is empty."""
    token = os.environ.get("IB_FLEX_TOKEN", "").strip()
    query = os.environ.get("IB_FLEX_QUERY_ID", "").strip()
    return (token, query) if token and query else None


def _get(url: str, params: dict[str, str]) -> ET.Element:
    req = urllib.request.Request(f"{url}?{urllib.parse.urlencode(params)}", headers=HEADERS)
    with urllib.request.urlopen(req, timeout=60) as resp:  # noqa: S310 - fixed https host
        return ET.fromstring(resp.read())  # noqa: S314 - IB over https


def fetch(token: str, query: str, *, tries: int = 10, wait: float = 5.0) -> ET.Element:
    """The statement XML. IB first returns a reference code, then the statement once it is built
    (error 1019 while it is not). Raises on anything else; messages never contain the token."""
    first = _get(ENDPOINT, {"t": token, "q": query, "v": "3"})
    if first.findtext("Status") != "Success":
        raise RuntimeError(f"ibkr: request refused: {first.findtext('ErrorMessage') or '?'}")
    ref, url = first.findtext("ReferenceCode") or "", first.findtext("Url") or ""
    for _ in range(tries):
        root = _get(url, {"t": token, "q": ref, "v": "3"})
        if root.tag == "FlexQueryResponse":
            return root
        if root.findtext("ErrorCode") != "1019":
            raise RuntimeError(f"ibkr: statement refused: {root.findtext('ErrorMessage') or '?'}")
        time.sleep(wait)
    raise RuntimeError("ibkr: statement still not ready")


def _day(s: str | None) -> dt.date | None:
    digits = (s or "").replace("-", "")[:8]
    return dt.datetime.strptime(digits, "%Y%m%d").date() if len(digits) == 8 else None  # noqa: DTZ007


def _num(s: str | None) -> float | None:
    return float(s) if s not in (None, "") else None


def _rows(stmt: ET.Element) -> list[dict[str, Any]]:
    account, last = stmt.get("accountId", ""), _day(stmt.get("toDate"))
    out: list[dict[str, Any]] = []

    def add(section: str, row_id: str, day: dt.date | None, **kw: Any) -> None:
        out.append({"date": day, "account": account, "section": section, "row_id": row_id} | kw)

    for t in stmt.iter("Trade"):
        add("trade", t.get("tradeID", ""), _day(t.get("tradeDate")), symbol=t.get("symbol"),
            asset=t.get("assetCategory"), currency=t.get("currency"),
            quantity=_num(t.get("quantity")), price=_num(t.get("tradePrice")),
            fee=-(_num(t.get("ibCommission")) or 0.0), fee_currency=t.get("ibCommissionCurrency"),
            order_ref=t.get("orderReference") or None)  # fmt: skip
    for c in stmt.iter("CashTransaction"):
        add("cash", c.get("transactionID", ""), _day(c.get("reportDate") or c.get("dateTime")),
            symbol=c.get("symbol") or None, currency=c.get("currency"),
            amount=_num(c.get("amount")), type=c.get("type"), description=c.get("description"))  # fmt: skip
    for p in stmt.iter("OpenPosition"):
        add("position", f"{p.get('symbol')}|{p.get('currency')}",
            _day(p.get("reportDate")) or last, symbol=p.get("symbol"),
            asset=p.get("assetCategory"), currency=p.get("currency"),
            quantity=_num(p.get("position")), price=_num(p.get("markPrice")))  # fmt: skip
    for b in stmt.iter("CashReportCurrency"):
        if b.get("currency") != "BASE_SUMMARY":
            add("balance", b.get("currency", ""), _day(b.get("toDate")) or last,
                currency=b.get("currency"), amount=_num(b.get("endingCash")))  # fmt: skip
    for n in stmt.iter("EquitySummaryByReportDateInBase"):
        add("nav", "nav", _day(n.get("reportDate")), currency=n.get("currency"),
            amount=_num(n.get("total")))  # fmt: skip
    for r in stmt.iter("ConversionRate"):
        add("rate", f"{r.get('fromCurrency')}{r.get('toCurrency')}", _day(r.get("reportDate")),
            symbol=r.get("fromCurrency"), currency=r.get("toCurrency"), price=_num(r.get("rate")))  # fmt: skip
    return out


def normalise(root: ET.Element, *, ingested_at: dt.datetime | None = None) -> pa.Table:
    """Statement XML -> one typed row per trade, cash transaction, position, balance, NAV, rate."""
    ingested_at = ingested_at or dt.datetime.now(dt.UTC)
    rows = [r for s in root.iter("FlexStatement") for r in _rows(s)]
    bad = [r["section"] for r in rows if r["date"] is None or not r["row_id"]]
    if bad:
        raise ValueError(f"ibkr: {len(bad)} row(s) without a date or id in {sorted(set(bad))}")
    cols = {k: [r.get(k) for r in rows] for k in SCHEMA.names}
    cols["source"] = [SOURCE] * len(rows)
    cols["ingested_at"] = [ingested_at] * len(rows)
    return pa.Table.from_pydict(cols, schema=SCHEMA)


def keep_stored(table: pa.Table, stored: list[pa.Table]) -> pa.Table:
    """``table`` plus the stored rows whose key it does not carry (yesterday's positions)."""
    seen = set(zip(*(table[k].to_pylist() for k in KEY), strict=True))
    kept = [
        old.filter(pa.array([k not in seen for k in zip(*(old[c].to_pylist() for c in KEY), strict=True)]))
        for old in stored
    ]  # fmt: skip
    return pa.concat_tables([table, *kept], promote_options="default").cast(SCHEMA)


def run(since: dt.date | None = None, *, dry_run: bool = False, client: Any = None) -> list[str]:
    """Fetch the statement (its period is set in the Flex Query; ``since`` is not used) and write
    the months it touches. Writes nothing while the IB credentials are empty."""
    creds = credentials()
    if creds is None:
        print("[ibkr] IB_FLEX_TOKEN or IB_FLEX_QUERY_ID is empty: nothing fetched", file=sys.stderr)
        return []
    table = normalise(fetch(*creds))
    cfg = data.settings(write=True)
    if cfg.role == "ingest" and table.num_rows:
        client = client or data.s3_client(write=True)
        months = {(d.year, d.month) for d in table["date"].to_pylist()}
        stored = [
            data.read_parquet(o["Key"], client=client, cfg=cfg)
            for o in data.list_keys(f"{data.RAW}{SOURCE}/{DATASETS[0]}/", client=client, cfg=cfg)
            if o["Key"].endswith("/data.parquet")
            and (_month(o["Key"]) in months)
        ]  # fmt: skip
        table = keep_stored(table, stored)
    return _base.write_partitions(
        table, source=SOURCE, dataset=DATASETS[0], cadence=CADENCE, dry_run=dry_run,
        client=client, cfg=cfg,
    )  # fmt: skip


def _month(key: str) -> tuple[int, int] | None:
    parts = dict(p.split("=", 1) for p in key.split("/") if "=" in p)
    return (int(parts["year"]), int(parts["month"])) if "year" in parts else None
