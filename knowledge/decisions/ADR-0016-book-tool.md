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
- **Later, in their own PRs**: the Interactive Brokers Flex ingest (`src/quant/data`, once the
  account and a token exist), limit checks (once the pods ADR fixes the limits), and a Book page
  in the hub.

Open, for the team; the defaults below hold until decided: reporting currency USD (per
`conventions.md`; GBP if the LLP is in the UK), NAV daily, average cost for realised P&L (to check
against UK tax rules with the solicitor), who may append to the journal.

## Consequences

- Every figure the fund reports is reproducible from the journal and the marks; correcting a
  mistake leaves a trace.
- Backtest and live results come from the same marks and can be compared, and real fees can
  later calibrate the backtester's cost model.
- Until the IB ingest exists, the journal is typed by hand and the marks are research prices: the
  figures are provisional.

## Alternatives considered

- A spreadsheet: quick, but not testable, easy to edit silently and hard to reconcile.
- The broker's reports alone: exact for the account, but they know nothing of pods or members' units.
- Feeding real fills through `backtest.run`: its fills are at the close plus a cost model, with
  one book and no capital flows or cost basis.
- Fund administration software: built for this, but paid and far more than a small fund needs now.
