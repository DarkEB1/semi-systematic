---
id: 2026-11-29-backtest-risk-core
type: agent-log
title: "First risk functions in tools/backtest: VaR, expected shortfall and a Sharpe range"
date: 2026-11-29
authors: [Claude]
owner: DarkEB1
status: draft
tags: [backtest, risk, infra]
related: [ADR-0017-backtest-risk-layer, ADR-0015-backtest-borrow-dividends, ADR-0014-backtest-engine, ADR-0013-backtest-tool-from-daniel-paleologo, 2026-11-26-backtest-borrow-dividends]
---

# First risk functions in tools/backtest: VaR, expected shortfall and a Sharpe range

## Task

@DarkEB1 asked to build the backtester into a basis for analysing a trade idea: risk and tail
statistics, regimes, assumptions, a report and a dashboard page. He approved the plan on
2026-11-29 after a research workflow (ten agents: his reference on extremal risk, the engine, the
platform, three literature surveys, one design, three adversarial reviews). This entry is the
second step of that plan, after borrow and dividends (PR #23). No skill or loop.

## Decisions with justification

- A new module `risk.py` that takes arrays and imports nothing from the engine, rather than more
  keys in `metrics`: ADR-0017.
- One range for every figure, from the stationary bootstrap, and it is called a range, not a
  bound. A reviewer's simulation on returns with clustered volatility found that such a 90%
  interval covers the truth about 72% of the time for a 99% VaR; I did not rerun it.
- A tail figure is gated on the number of separate tail events, not of tail days: twenty tail
  days in one bad week are one event. The thresholds (20 and 5 events, 5 days apart) are defaults.
- The normal VaR and ES are in the table as a yardstick only.
- Left for the next PRs, one at a time: shape and concentration, drawdowns, the tail fit, regimes,
  the report and the dashboard page.
- Two answers from the owner that later steps depend on: `scipy` is declared when the tail fit
  lands, and everything is tested on synthetic series until a dataset is promoted.

## Summary

Done: `var_es`, `sharpe_range` and `backtest.risk.stationary_bootstrap`, version 0.5.0, 22 tests,
README section, ADR-0017. Nothing was run on real data. On a simulated 20-year series (5200 days)
`var_es` plus `sharpe_range` took 1.2 seconds and peaked at 345 MB.

## Files touched

- [tools/backtest/src/backtest/risk.py](../../tools/backtest/src/backtest/risk.py)
- [tools/backtest/tests/test_risk.py](../../tools/backtest/tests/test_risk.py)
- [tools/backtest/src/backtest/__init__.py](../../tools/backtest/src/backtest/__init__.py)
- [tools/backtest/tests/test_import.py](../../tools/backtest/tests/test_import.py)
- [tools/backtest/pyproject.toml](../../tools/backtest/pyproject.toml)
- [tools/backtest/README.md](../../tools/backtest/README.md)
- [knowledge/decisions/ADR-0017-backtest-risk-layer.md](../decisions/ADR-0017-backtest-risk-layer.md)
- [knowledge/INDEX.md](../INDEX.md)
- [uv.lock](../../uv.lock)

## Files relied on

- [tools/backtest/src/backtest/result.py](../../tools/backtest/src/backtest/result.py)
- [tools/backtest/src/backtest/haircut.py](../../tools/backtest/src/backtest/haircut.py)
- [tools/backtest/src/backtest/metrics.py](../../tools/backtest/src/backtest/metrics.py)
- [knowledge/decisions/ADR-0013-backtest-tool-from-daniel-paleologo.md](../decisions/ADR-0013-backtest-tool-from-daniel-paleologo.md)
- [knowledge/decisions/ADR-0014-backtest-engine.md](../decisions/ADR-0014-backtest-engine.md)
- [tools/AGENTS.md](../../tools/AGENTS.md)
- [tools/README.md](../../tools/README.md)
- [knowledge/AGENTS.md](../AGENTS.md)

## PR

[#24](https://github.com/DarkEB1/semi-systematic/pull/24)
