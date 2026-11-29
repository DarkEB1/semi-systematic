---
id: ADR-0017-backtest-risk-layer
type: decision
title: "ADR-0017: tools/backtest gets a risk layer that reads a finished run"
date: 2026-11-29
authors: [DarkEB1]
owner: DarkEB1
status: accepted
tags: [backtest, risk, infra]
related: [ADR-0013-backtest-tool-from-daniel-paleologo, ADR-0014-backtest-engine, ADR-0015-backtest-borrow-dividends, conventions]
---

# ADR-0017: tools/backtest gets a risk layer that reads a finished run

## Context

`backtest` 0.4.0 summarises a run with ten numbers (`metrics`): return, volatility, Sharpe, the
worst drawdown, costs. None says how much a day or a month can lose, how far the Sharpe would move
on another draw of the same history, or where a loss beyond the worst day in the sample may lie.
The backtester is to become the first place an idea is analysed, so those answers have to come
from it. The engine itself has to stay simple.

## Decision

`backtest` 0.5.0 starts a risk layer, built one function at a time under these rules:

- **After the fact.** A risk function takes the daily returns (or a `Result`) of a finished run
  and returns a table or a dict. It never changes the engine, and `metrics` keeps its ten keys.
- **Arrays in.** The functions in `risk.py` take any array of returns and import nothing from the
  engine, so they can move to a tool of their own on a second use.
- **One interval.** Every range is the 5th to 95th percentile over the stationary bootstrap
  (Politis and Romano 1994), mean block 21 days, 2000 histories, with the seed as an argument. It
  is called a range and never a bound: on returns whose volatility clusters it covers the truth
  less often than 90%.
- **No figure without data.** A tail figure counts the separate tail events behind it (losing
  days in the worst share that are more than 5 days apart). Under 20 it is flagged; under 5 it
  is replaced by "not enough data". The two thresholds and the block length are this tool's
  defaults, not from a source.
- **Sources.** Every function names where its method comes from in its docstring and in the README.
- **Dependencies.** `numpy` and `polars` as before. `scipy` will be declared by the function that
  first needs an optimiser (the fit of a tail distribution); it is already in the lock.

This PR ships `var_es` (empirical value at risk and expected shortfall, with a normal yardstick),
`sharpe_range` and the bootstrap. Each later function is a `(minor)` line unless it sets a new
convention.

## Consequences

- A run can be read for risk with one call, and each figure says how much to trust it.
- The layer is outside ADR-0013: that record limits the evaluation layer (`haircut.py`,
  `splits.py`, `pnl.py`) to one lecture and stands as is. `sharpe_range` is the interval of one
  pre-chosen strategy; `evaluate` remains the answer once several were tried.
- The second-use rule is waived once more for this tool, on the owner's decision of 2026-11-29: no
  experiment uses these functions yet, and nothing is shown on real data until a dataset is
  promoted. The tests use series built by hand and simulated ones.
- A bootstrap of 2000 histories of a 20-year run holds a few hundred megabytes for a moment.

## Alternatives considered

- More keys in `metrics`: it would turn a ten-number summary into a slow call with a seed.
- Analytic standard errors (Lo 2002 and Mertens 2002 for the Sharpe, order statistics for a
  quantile): each has its own assumptions (independent or normal returns); one bootstrap gives
  every figure the same kind of range and keeps runs of bad days together.
- A separate `risk` tool now: `tools/README.md` foresees one, but there is no second user yet.
