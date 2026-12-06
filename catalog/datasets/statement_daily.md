---
id: statement_daily
type: dataset
title: statement_daily
date: 2026-12-04
authors: [lucasvilliers]
owner: lucasvilliers
status: draft
tags: [portfolio, data, infra]
datasets: [statement_daily]
---

# statement_daily

The fund's Interactive Brokers account statement in long format: one row per trade, cash
transaction, open position, cash balance, NAV and FX rate per day, told apart by `section`. Raw
lands under `raw/ibkr/statement_daily/year=YYYY/month=MM/`; view `ibkr_statement_daily`. Read by
`quant.fund` and the hub's Book page (ADR-0016). Never promoted: it is the fund's own record, not
research data.

`status: draft` until the IB account, the Flex token and the query exist; data-health skips a
draft dataset. Set it to `active` with the first stored statement.

## Source

- source: ibkr
- url: https://ndcdyn.interactivebrokers.com/AccountManagement/FlexWebService/SendRequest
- licence: our own account data, through IB's free Flex Web Service.

Fetched by `src/quant/ingest/ibkr.py` with `IB_FLEX_TOKEN` and `IB_FLEX_QUERY_ID` (repository
secrets); with either empty it fetches nothing and writes nothing. The Activity Flex Query sets
the period (last 7 days is enough nightly; a longer one for a backfill) and must include Trades,
Cash Transactions, Open Positions, Cash Report, Net Asset Value in Base (daily) and Conversion
Rates, with dates as `yyyyMMdd`. Positions and balances are only as of the statement's last day,
so a run keeps the stored rows of other `(date, section, row_id)` keys in the months it rewrites.

## Cadence

- cadence: daily
- lag_days: 1

IB builds the day's statement after the close; the nightly run stores the previous business day.

## Schema

| column | type | units | description |
|---|---|---|---|
| date | date | calendar day | Trade, report or settlement date of the row |
| account | string | | IB account id |
| section | string | | `trade`, `cash`, `position`, `balance`, `nav` or `rate` |
| row_id | string | | IB trade or transaction id; `symbol\|currency` (position), currency (balance), `nav`, pair (rate) |
| symbol | string | | IB symbol; `EUR.USD` for an FX trade; the from-currency for a rate |
| asset | string | | IB asset category (`STK`, `CASH`, `FUT`, ...) |
| currency | string | ISO code | Currency of the price or amount; the to-currency for a rate |
| quantity | float64 | units | Signed trade quantity or position |
| price | float64 | `currency` per unit | Trade price, mark, or rate |
| amount | float64 | `currency` | Cash transaction, ending cash balance, or NAV (base currency) |
| fee | float64 | `fee_currency` | IB commission on a trade, positive |
| fee_currency | string | ISO code | Currency of the commission |
| order_ref | string | | The order reference typed in the ticket: the pod's book name |
| type | string | | IB cash transaction type (`Dividends`, `Other Fees`, `Deposits/Withdrawals`, ...) |
| description | string | | IB's description of a cash transaction |
| source | string | | Constant `ibkr` |
| ingested_at | timestamp[us, UTC] | | When the row was fetched |

## Known gaps

- Positions and balances exist only for the days a run stored; earlier days are marked with the
  day's fill prices by `quant.fund`.
- Futures and options multipliers are not stored (the book tool does not model them yet).

## Owner

lucasvilliers. Problems go to the data-health issue for this dataset.
