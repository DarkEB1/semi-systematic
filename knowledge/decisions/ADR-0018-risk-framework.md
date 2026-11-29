---
id: ADR-0018-risk-framework
type: decision
title: "ADR-0018: the fund sizes and reviews every trade by the three-pillar risk framework"
date: 2026-11-29
authors: [DarkEB1]
owner: DarkEB1
status: accepted
tags: [risk, portfolio]
related: [risk-framework, strategy, 2026-11-15-fund-setup-trade-ideas-and-structure, 2026-11-22-weekly-updates-and-goals]
---

# ADR-0018: the fund sizes and reviews every trade by the three-pillar risk framework

## Context

The [2026-11-15 meeting](../meetings/2026-11-15-fund-setup-trade-ideas-and-structure.md) dropped
majority votes on every trade for per-member books with a Kelly sizing cap, and left the limits,
the cap and the pool vote to become an ADR once a proposal existed. The
[2026-11-22 meeting](../meetings/2026-11-22-weekly-updates-and-goals.md) set the risk framework as
the next goal. Members will mostly trade on discretion, with the occasional quant strategy, so the
framework has to be short enough to hold in the head and exact enough to compute.

## Decision

Adopt [the risk framework](../context/risk-framework.md) as the standing rule for every trade in a
member's book and in the shared pool. In short:

- A trade is taken only if our probability of being right is above the break-even probability the
  price implies, `p > p*`, after costs. The edge `p − p*` is split into premium and view.
- Size is the Kelly size on that edge, divided by one fund-wide risk aversion `γ`, scaled by
  momentum `m` and the drawdown cushion `c`, less the overlap `β` with the book:
  `s = m · c · s* / γ − β`, never below zero. Size is the share of the book lost at the exit.
- The pool is a shared book. A member takes the trade in their own book first; the pool sizes it
  on the other members' average probability, every one of which must be above break-even. Pool
  profit and loss is shared equally.
- Nothing changes until a threshold fixed in advance is crossed; then the response is mechanical
  and a written review is forced. `m`, `c` and the loss alarm move in quarters.
- Probabilities are scored against the price's, and results against the expected value claimed.

The values of `γ`, the drawdown limits and the other thresholds are not set here; the framework
lists them under "Still to be set", and setting them is a minutes line, not a new ADR.

## Consequences

- Every trade needs a ticket written before entry: `G`, `L`, `T`, `p`, `π` where known, the
  volatility, the overlap with the rest of the book and the thesis. Tickets and positions are not stored in this public repo.
- A trade entered against the trend starts at reduced size, and a book in drawdown trades smaller
  until it recovers. Both cost return when we were right early.
- The formulas need tested code and a dashboard page before members can use them; that is the
  next step, as a tool with its own ADR. Live monitoring waits for the book tool and a private
  home for tickets.
- The framework holds only if the probabilities are honest, so `γ` carries all the caution and
  `p` is never shaded.

## Alternatives considered

- The pool as a loan to a member, charged a rate that rises with use: the member's risk would
  never grow past their own book, so nothing would be scaled, and the vote would check only the
  exit.
- Caution in both the probabilities and the size: a shaded `p` cannot be scored against outcomes,
  and the two haircuts multiply into one number anyway.
- A continuous drawdown cushion and a single trend signal: sizes would change every day. Steps of
  a quarter change size only when something has happened.
- The confidence number alone as momentum: it ignores the trend a trade is entered into and
  leans on normal moves. Taking the lower of trend and confidence covers both gaps without
  counting one move twice.
- Scaling size by volatility: size is already the loss at the exit, so it would count the same
  risk twice.
