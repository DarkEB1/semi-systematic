# fund: the fund's real books

How the fund keeps track of its real trades, money and members, from the IB account to the Book
page of the hub. The design and its reasons are [ADR-0016](../knowledge/decisions/ADR-0016-book-tool.md).

## The idea in one paragraph

Every movement of the fund's money is an **event** with a date: a trade, a dividend, a fee, a
member's subscription, cash given to a pod. Events are never edited; a mistake is cancelled by a
new event. Every day, the events so far are **replayed** to rebuild the books: positions, cash,
NAV, realised and unrealised P&L, per pod and for the fund, and each member's units. The result is
then **reconciled** with Interactive Brokers: the figures are official only when we agree with IB.

## Where the events come from

| source | filled by | holds |
|---|---|---|
| IB statement, `raw/ibkr/statement_daily` | the nightly workflow, automatically | trades, dividends, interest, fees; IB's closing marks and FX rates; IB's positions, cash and NAV |
| hand journal, [`journal.csv`](journal.csv) | us, a few rows a year | what IB cannot know: whose money came in or out, the cash each pod was given, corrections |

Nothing IB knows is ever typed by hand. The books are valued with IB's own marks and FX rates, not
with research prices, so they match the account.

```text
IB account ──nightly Flex statement──▶ raw/ibkr/statement_daily ─┐
                                                                  ├─▶ replay ─▶ books ─▶ Book page
Book page form ──pull request──▶ fund/journal.csv ───────────────┘              │
                                                                    reconcile ◀─┘ (vs IB's positions, cash, NAV)
```

## What each member does

**Placing an order at IB.** Type your pod's name (your book, e.g. `lucas`) in the order's
**order reference** field. The fill then lands in your book. A fill without a known name lands in
`unassigned`, which the Book page shows; ask the person who keeps the journal to sort it out.

**Putting money in or taking it out.** Wire the money to the IB account, then add a
`subscription` (or `redemption`) row for it (below). Units are bought or sold at the day's NAV per
unit before the money, so a newcomer never shares in gains made before they joined.

**Looking at the books.** `just dashboard`, then the page **book** (see
[the hub's README](../dashboards/hub/README.md) for opening it in a browser):

- NAV, NAV per unit, the day's P&L and the unrealised P&L;
- the reconciliation: green when we agree with IB, otherwise one line per difference;
- tables: books (pods), positions, cash per currency, members' units, realised trades, the fund day
  by day, and the hand journal.

With no data the page says what is missing; it never shows made-up figures.

## Adding a row to the hand journal

From the Book page's form, **Add to the journal**:

1. Pick the kind and fill in its fields. Amounts are typed positive.

   | kind | when | fields |
   |---|---|---|
   | `subscription` | a member's money arrived in the IB account | date, member, amount, currency |
   | `redemption` | money left the account for a member | date, member, amount, currency |
   | `transfer` | the pool gives cash to a pod, or takes it back | date, book (from), to book, amount |
   | `cash` | a cost or income IB does not show (rare) | date, book, amount (signed), note |
   | `reverse` | a row was wrong: cancel it, then add the right one | the id to cancel, note |

2. **Check** replays the whole journal with the row. A malformed row, a reversal of an unknown
   id, or a redemption of more units than the member holds is refused with the reason. Nothing is
   written.
3. **Open the pull request** appends the row to `journal.csv` on a branch from `main` and opens a
   PR, without touching your checkout. It needs `GH_TOKEN` in `.env` (a classic token with the
   `repo` scope).
4. **Another member approves the PR** once the row matches the IB account. Merged, it is on the
   page the next time it loads.

Without a token, edit `journal.csv` on github.com (pencil, then "Propose changes"): one line per
row, columns `id,date,book,kind,instrument,quantity,price,currency,amount,fee,member,to_book,reverses,note`,
for example `m20261206T153000,2026-12-06,pool,capital,,,,USD,5000,,lucas,,,first subscription`.
Ids must be unique; never edit or delete an existing line.

## How the numbers are made

- **Realised P&L**: on the part of a position a trade closes, quantity times (price minus average
  cost). Bought 4 SPY at 600, sold 2 at 612: +24.
- **Unrealised P&L**: on what is still held, quantity times (today's mark minus average cost).
- **Cash** is kept per currency, as IB keeps it; a USD to EUR trade converts cash, it is not a
  position.
- **NAV** is cash plus positions at IB's marks, in USD (IB's base currency); **NAV per unit** is NAV
  over units, and its change is the fund's return, so money coming in is never counted as a gain.
- Dividends, interest and fees go to the `pool` book.

The arithmetic is in [`tools/book`](../tools/book/README.md); the glue that reads the journal and
the IB statement is `src/quant/fund.py` (`fund_entry.py` for the form); the nightly import is
`src/quant/ingest/ibkr.py`.

## Setting it up (once)

1. Open the IB account.
2. In IB's Client Portal, Reporting, Flex Queries: create the Flex Web Service token and an
   Activity Flex Query with the sections listed in
   [the dataset README](../catalog/datasets/statement_daily.md).
3. Add `IB_FLEX_TOKEN` and `IB_FLEX_QUERY_ID` as repository secrets on GitHub (never in a file or
   a chat). Until both are set, the nightly import does nothing.
4. Add each member's subscription and each pod's cash with the form.
5. Once a statement is stored, set the dataset README's `status` to `active`, so data-health
   watches it.

## Still open

Decided by the team, with these defaults until then: USD as the reporting currency (GBP if the
LLP is in the UK), average cost for realised P&L (to check with the solicitor against UK tax
rules), daily NAV. Members' subscriptions are in git, so every member sees them. Not built yet:
limit checks per pod (they wait for the pods ADR), futures and options (no contract multiplier).
