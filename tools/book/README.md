# book

The fund's real books. Every event that moves the fund's money goes into one append-only
journal; `replay` turns it, with the day's marks, into positions, cash, NAV and P&L per book and
for the fund, the units each member holds, and `reconcile` checks the result against the broker.
It is the live counterpart of [backtest](../backtest/README.md), whose `Market` it uses for marks
and FX rates. Design: [ADR-0016](../../knowledge/decisions/ADR-0016-book-tool.md).

## Use

```python
from backtest import Market
from book import journal, reconcile, replay

j = journal(
    [
        {"id": "1", "date": d1, "book": "pool", "kind": "capital", "member": "lucas",
         "amount": 5000, "currency": "USD"},
        {"id": "2", "date": d1, "book": "pool", "kind": "transfer", "amount": 2000,
         "currency": "USD", "to_book": "lucas"},
        {"id": "3", "date": d2, "book": "lucas", "kind": "fill", "instrument": "SPY",
         "quantity": 4, "price": 450.0, "currency": "USD", "fee": 1.0},
    ]
)  # fmt: skip
b = replay(j, market)  # market: marks (SPY) and FX spots (EURUSD ...)

b.daily  # fund: nav, flows, pnl, realised, unrealised, fees, income, units, nav_per_unit, ret
b.books  # the same per book (pod), ret time-weighted over flows
b.positions  # quantity, avg_cost, mark, value, unrealised per book and instrument
b.cash  # balance per book and currency
b.realised  # one row per fill that reduced a position
b.members  # units, value and share per member
reconcile(b, statement, day, nav=broker_nav)  # empty when we agree with the broker
```

## The journal

One row per event, never edited: a mistake is cancelled by a `reverse` row and the right event
is appended. Columns are `book.SCHEMA`; a row leaves out what its kind does not use.

| kind | needs | effect |
|---|---|---|
| `fill` | `instrument`, `quantity` (signed), `price`, `currency`, optional `fee` | a position moves at an average cost; `EUR.USD` is a currency conversion instead |
| `cash` | `amount` (signed), `currency`, a `note` saying what it is | dividend, interest, fee, borrow, tax |
| `capital` | `member`, `amount` (> 0 in, < 0 out), `currency` | units issued or cancelled |
| `transfer` | `amount` > 0, `currency`, `to_book` | cash from `book` to `to_book` |
| `reverse` | `reverses` (an id) | cancels that event |

## How the numbers are made

- Cash is kept per currency, as the broker keeps it. Positions are marked at their last
  observation on or before the day and converted at that day's rate (last observation too).
- `pnl = nav - prev_nav - flows`. Of it, `realised` is `closed quantity x (price - avg_cost)` on
  the part of a position a fill reduces (fees apart, in `fees`); `unrealised` is the level
  `quantity x (mark - avg_cost)`; the rest is income, fees and FX on cash.
- Units: the day's subscriptions and redemptions deal at `(nav - capital) / units`, the NAV per
  unit before them; the first at `unit_price` (1.0). `ret` is the change in NAV per unit, so money
  coming in is never counted as a gain.
- An event dated on a day with no market data lands on the next market date.

## Limits

Average cost only; no FX forwards, futures or options (a contract multiplier is not modelled);
the marks are whatever `Market` holds, so until the broker's own marks are ingested the figures
are provisional; limit checks and the broker ingest are later steps (ADR-0016).

## Tests

`uv run pytest tools/book/tests -q`: hand-computed cases for a long, a short and a flip, FX
conversion and a foreign stock, units, transfers, a reversal, a weekend event, reconciliation
and the malformed journals that must raise.
