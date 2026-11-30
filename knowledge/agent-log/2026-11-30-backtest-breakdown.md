---
id: 2026-11-30-backtest-breakdown
type: agent-log
title: "Losses by instrument and cause, and exposure, in tools/backtest"
date: 2026-11-30
authors: [Claude]
owner: DarkEB1
status: draft
tags: [backtest, risk, infra]
related: [ADR-0017-backtest-risk-layer, 2026-11-30-backtest-shape, 2026-11-30-backtest-tail-diagnostics]
---

# Losses by instrument and cause, and exposure, in tools/backtest

## Task

The statistics of the plan @DarkEB1 approved on 2026-11-29 that need the positions of a run
(left out of [2026-11-30-backtest-shape](2026-11-30-backtest-shape.md), which takes arrays):
which instrument and which cause made the losses, and how exposed the book was. No skill or loop.

## Decisions with justification

- A new module `breakdown.py` that reads a `Result`, under ADR-0017 ("a risk function takes the
  daily returns or a `Result`"), so no new decision record. Three functions: `worst_days`,
  `drawdown_breakdown` and `exposure`. No engine change: they rearrange `Result.pnl`,
  `Result.positions` and `Result.daily`.
- Amounts are fractions of NAV: of the previous close for a day, of the peak for a drawdown, so
  the split adds up to the day's return and to minus the depth.
- The plan had "the loss from a caller-set shock on the largest single name". `exposure` gives
  the largest long and the largest short weight instead, with the instrument and the day: the
  loss of an adverse move of `x` is `x` times the weight, so a shock function would only
  multiply two numbers. The docstring says a short can lose more than its weight.
- `top_share` is the largest absolute instrument P&L over the sum of absolute instrument P&L,
  so it stays between 0 and 1 when the total P&L is small or negative.
- `cost` holds what the cost model charged, so the borrow fee of a short is there with the
  trading cost, and `cashflow` holds dividends and carry. `worst_days` lists losing days only.
  Both came out of the review of the PR.
- Known and left as is: `exposure` returns the two dates as date objects, which a saved report
  will have to turn into text, and a currency pair quoted against the book's own currency is
  long or short by the sign of its value, the opposite of the sign `net` gives it.
- No ranges and no sources: nothing is estimated.

## Summary

Done: `worst_days`, `drawdown_breakdown`, `exposure`, version 0.12.0, 11 tests, README. The tests
run the engine on a two-instrument book whose numbers are worked by hand. Nothing was run on real
data.

## Files touched

- [tools/backtest/src/backtest/breakdown.py](../../tools/backtest/src/backtest/breakdown.py)
- [tools/backtest/tests/test_breakdown.py](../../tools/backtest/tests/test_breakdown.py)
- [tools/backtest/src/backtest/__init__.py](../../tools/backtest/src/backtest/__init__.py)
- [tools/backtest/tests/test_import.py](../../tools/backtest/tests/test_import.py)
- [tools/backtest/pyproject.toml](../../tools/backtest/pyproject.toml)
- [tools/backtest/README.md](../../tools/backtest/README.md)
- [knowledge/INDEX.md](../INDEX.md)
- [uv.lock](../../uv.lock)

## Files relied on

- [knowledge/decisions/ADR-0017-backtest-risk-layer.md](../decisions/ADR-0017-backtest-risk-layer.md)
- [tools/backtest/src/backtest/result.py](../../tools/backtest/src/backtest/result.py)
- [tools/backtest/src/backtest/risk.py](../../tools/backtest/src/backtest/risk.py)
- [tools/backtest/tests/test_attribution.py](../../tools/backtest/tests/test_attribution.py)

## PR

[#33](https://github.com/DarkEB1/semi-systematic/pull/33)
