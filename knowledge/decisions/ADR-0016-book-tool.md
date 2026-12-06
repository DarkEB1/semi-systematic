---
id: ADR-0016-book-tool
type: decision
title: "ADR-0016: tools/book keeps the fund's real books from an append-only journal"
date: 2026-11-29
authors: [lucasvilliers]
owner: lucasvilliers
status: proposed
tags: [portfolio, risk, infra]
related: [ADR-0014-backtest-engine, ADR-0002-tools-are-isolated-packages, 2026-11-15-fund-setup-trade-ideas-and-structure]
---

# ADR-0016: tools/book keeps the fund's real books from an append-only journal

## Context

The [2026-11-15 meeting](../meetings/2026-11-15-fund-setup-trade-ideas-and-structure.md) agreed
that idea pods, the Kelly sizing cap and any vote "do not work without auditable trade records,
NAV and PnL", and left that action unclaimed. The backtester (ADR-0014) keeps books for simulated
fills; the fund needs the same for real ones, plus what a simulation never has: members putting
money in at different dates, several books in one account, realised against unrealised P&L, and
figures that must agree with the broker's. Research prices (FRED noon fixings, flat spreads) will
not match the broker's marks, fees or financing, so the broker is the source of truth. The number
0015 is skipped: it was used by the closed PR #19 and may come back.

## Decision

A new tool, `tools/book` (0.1.0), depending on `backtest` for `Market` (marks and FX rates) and on
`polars`. It reads a journal and returns tables; it reads no file, bucket or broker itself.

- **Journal**: one append-only table of events, each with an `id`, a `date` and a `book` (a pod or
  `pool`). Kinds: `fill` (instrument, quantity, price, currency, fee), `cash` (dividend, interest,
  fee, borrow, tax: an amount in a currency), `capital` (a member subscribes or redeems), `transfer`
  (cash between books). A mistake is never edited: a `reverses` column cancels an event and a new
  one replaces it.
- **Cash per currency**, as a broker keeps it. An FX trade is a conversion between two cash
  balances, not a position. Securities are positions with an average cost in their currency.
- **Replay**, every market date from the first event: positions, cash, marks at the last
  observation on or before the day, NAV per book and for the fund in one reporting currency; P&L
  split into realised (on the part of a position that is reduced), unrealised (quantity times mark
  minus average cost) and the rest (income, fees, FX translation of cash).
- **Units**: the fund issues units. A subscription on day d buys units at that day's NAV per unit
  before the subscription; a redemption sells them the same way. A member's share is their units.
- **Reconciliation**: positions and cash per currency against a broker statement, with a
  tolerance; every difference is a row, and the figures are official only when there is none.
- **Live inputs** (`quant.fund`): the hand journal `fund/journal.csv` holds only what the broker
  cannot know (members' capital, transfers between books, reversals). Everything else comes from
  the Interactive Brokers Flex statement, ingested nightly as `raw/ibkr/statement_daily`
  (`quant.ingest.ibkr`, `IB_FLEX_TOKEN` and `IB_FLEX_QUERY_ID` as repository secrets; with either
  empty it writes nothing): fills, dividends, interest and fees become journal events, IB's marks
  and FX rates are the market, and IB's positions, cash and NAV are what we reconcile against.
  A fill goes to the book named in the order's IB order reference, else to `unassigned`; income
  and fees go to `pool`. IB deposits are not booked from IB, so a deposit missing from the
  journal shows as a cash difference. The hub's Book page shows the result and says what is
  missing when there is nothing to show; it never shows made-up figures. Its form adds a journal
  row by opening a pull request (`quant.fund_entry`), checked by replaying the journal with it;
  another member approves it against the IB account, so every hand-typed row is seen by two people.
- **Later, in their own PRs**: limit checks (once the pods ADR fixes the limits).

Open, for the team; the defaults below hold until decided: reporting currency USD (per
`conventions.md`; GBP if the LLP is in the UK), NAV daily, average cost for realised P&L (to check
against UK tax rules with the solicitor). Who may append to the journal: any member proposes,
another approves the pull request.

## Consequences

- Every figure the fund reports is reproducible from the journal and the marks; correcting a
  mistake leaves a trace.
- Backtest and live results come from the same marks and can be compared, and real fees can
  later calibrate the backtester's cost model.
- Until the IB account and its Flex query exist, there is nothing to replay and the Book page
  says so.
- Every pod must type its book name in the order reference; a forgotten one lands in `unassigned`
  and is visible on the page.

## Alternatives considered

- A spreadsheet: quick, but not testable, easy to edit silently and hard to reconcile.
- The broker's reports alone: exact for the account, but they know nothing of pods or members' units.
- Feeding real fills through `backtest.run`: its fills are at the close plus a cost model, with
  one book and no capital flows or cost basis.
- Fund administration software: built for this, but paid and far more than a small fund needs now.
