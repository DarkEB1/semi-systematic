---
id: 2026-11-30-backtest-shape
type: agent-log
title: "Shape of the returns and worst periods in tools/backtest"
date: 2026-11-30
authors: [Claude]
owner: DarkEB1
status: draft
tags: [backtest, risk, infra]
related: [ADR-0017-backtest-risk-layer, 2026-11-29-backtest-drawdowns, 2026-11-29-backtest-risk-core]
---

# Shape of the returns and worst periods in tools/backtest

## Task

Fourth step of the plan @DarkEB1 approved on 2026-11-29 (see
[2026-11-29-backtest-risk-core](2026-11-29-backtest-risk-core.md)): the statistics on the shape
of the return distribution and on its dependence on single days. No skill or loop.

## Decisions with justification

- Two functions in `risk.py` under the rules of ADR-0017, so no new decision record: `shape` (one
  table of ten statistics, each with a note when it should be distrusted) and `worst_periods`.
- Skew is given twice. The quantile version cannot be set by one day; the moment version is the
  one readers know. The moment kurtosis carries a note when one day holds over half of the fourth
  powers, instead of being removed: the reader sees both the number and the reason to ignore it.
- The three thresholds (0.1 of the squared deviations, 0.5 of the fourth powers, 0.1 of
  autocorrelation) and the five best days are defaults of this tool. The docstring and the README
  say so.
- `shape` gives no ranges. A range on a moment that one day sets would mislead; the note is the
  reliability statement here.
- `worst_periods` uses overlapping windows of 1, 5 and 21 trading days and takes no calendar.
  They stand in for the worst calendar week and month of the plan but are not the same figure: a
  short week or a long month can lose more than the window shows.
- The two single-day shares are taken on deviations from the mean, like the volatility and the
  kurtosis they qualify. A constant series returns NaN for every ratio and no note.
- Left for the step that reads a `Result`: the top instrument's share of P&L, the worst days
  split by instrument and cause, exposure and the single-name shock. They need positions, and
  `risk.py` takes arrays only.

## Summary

Done: `shape`, `worst_periods`, version 0.7.0, 10 tests, README. Nothing was run on real data.

## Files touched

- [tools/backtest/src/backtest/risk.py](../../tools/backtest/src/backtest/risk.py)
- [tools/backtest/tests/test_risk.py](../../tools/backtest/tests/test_risk.py)
- [tools/backtest/src/backtest/__init__.py](../../tools/backtest/src/backtest/__init__.py)
- [tools/backtest/tests/test_import.py](../../tools/backtest/tests/test_import.py)
- [tools/backtest/pyproject.toml](../../tools/backtest/pyproject.toml)
- [tools/backtest/README.md](../../tools/backtest/README.md)
- [knowledge/INDEX.md](../INDEX.md)
- [uv.lock](../../uv.lock)

## Files relied on

- [knowledge/decisions/ADR-0017-backtest-risk-layer.md](../decisions/ADR-0017-backtest-risk-layer.md)
- [knowledge/agent-log/2026-11-29-backtest-drawdowns.md](2026-11-29-backtest-drawdowns.md)
- [tools/README.md](../../tools/README.md)

## PR

[#28](https://github.com/DarkEB1/semi-systematic/pull/28)
