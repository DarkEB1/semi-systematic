---
id: ADR-0019-risk-tool
type: decision
title: "ADR-0019: tools/risk holds the risk framework's formulas, and the hub gets a risk page"
date: 2026-11-29
authors: [DarkEB1]
owner: DarkEB1
status: accepted
tags: [risk, portfolio, infra]
related: [ADR-0018-risk-framework, risk-framework, ADR-0002-tools-are-isolated-packages, ADR-0017-backtest-risk-layer]
---

# ADR-0019: tools/risk holds the risk framework's formulas, and the hub gets a risk page

## Context

[ADR-0018](ADR-0018-risk-framework.md) adopted [the risk framework](../context/risk-framework.md).
Its formulas are only prose until they are code, and members cannot try a real idea against them.
The hub's pages may only display numbers that tested code computed, and shared code lives in an
isolated tool; adding a tool is an ADR ([ADR-0002](ADR-0002-tools-are-isolated-packages.md)).
The reuse rule asks for a second use before code becomes a tool: here the framework is the
fund's standing rule, and the page, the pool vote and later monitoring all need the same numbers.

## Decision

- Add `tools/risk`, version 0.1.0, with no dependencies: one small function per formula of the
  framework, in three modules that follow the pillars (`edge`, `sizing`, `review`). Every value
  the fund has not set (`γ`, `D`, thresholds) is an argument.
- Add a `risk` page to the hub: a member enters one ticket and sees the break-even probability,
  the edge split, the Kelly size, the momentum and cushion steps, the size held and the notional.
  The page converts units and lays out; it computes nothing itself and stores nothing.
- `γ = 4` and `D = 20%` on the page are placeholders to try values with, not decisions.

## Consequences

- A change to the framework is a change to the document, this tool and its tests together.
- The page takes the number of trends against the trade as an input, since it reads no prices.
  `risk.trend` computes it from a value series for a caller that has one.
- VaR and expected shortfall stay in `backtest` ([ADR-0017](ADR-0017-backtest-risk-layer.md));
  the tool does not duplicate them.
- Not done: storing tickets, reading the books, checking thresholds on live positions. Those wait
  for the book tool and a private home for tickets, since this repo is public.
- Costs nothing: no new third-party dependency, no paid service.

## Alternatives considered

- Formulas inside the dashboard page: the hub forbids it, and the pool vote and monitoring would
  copy them.
- A `Ticket` class with one `assess` method in the tool: the unit conventions (percent, days) are
  the page's, and nothing else needs the object yet. Plain functions are less code.
- Building monitoring now: it would sit on an unmerged branch and on a ticket store nobody has
  designed.
