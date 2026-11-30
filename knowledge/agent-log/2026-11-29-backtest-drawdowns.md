---
id: 2026-11-29-backtest-drawdowns
type: agent-log
title: "Drawdown table and drawdown risk in tools/backtest"
date: 2026-11-29
authors: [Claude]
owner: DarkEB1
status: draft
tags: [backtest, risk, infra]
related: [ADR-0017-backtest-risk-layer, 2026-11-29-backtest-risk-core, 2026-11-26-backtest-borrow-dividends]
---

# Drawdown table and drawdown risk in tools/backtest

## Task

Third step of the plan @DarkEB1 approved on 2026-11-29 (see
[2026-11-29-backtest-risk-core](2026-11-29-backtest-risk-core.md)): the drawdown statistics of the
risk layer. No skill or loop.

## Decisions with justification

- Two functions in `risk.py` under the rules of ADR-0017, so no new decision record: `drawdowns`
  (the deepest episodes) and `drawdown_risk` (the realised worst, its place among resampled
  histories, and a planning figure).
- The planning figure resamples with the mean return set to zero. The realised worst drawdown of
  a tuned strategy is flattered twice, by the tuning and by the edge that may not persist;
  removing the edge is the conservative reading. Ruled out: a table of stop-out probabilities at
  several levels, since the fund has set no stop level.
- The planning figure is given only for a run of at least five horizons (five years for the
  default). The factor is a default of this tool.
- Depths are positive fractions, like the losses in `var_es`; `metrics` keeps its negative
  `max_drawdown`. The README says so.
- A drawdown that starts from the starting capital has no peak day, so `peak` is null there.

## Summary

Done: `drawdowns`, `drawdown_risk`, version 0.6.0, 6 tests, README. The planning figure is
checked against a direct simulation of independent normal returns. Nothing was run on real data.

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
- [tools/backtest/src/backtest/metrics.py](../../tools/backtest/src/backtest/metrics.py)
- [tools/backtest/src/backtest/result.py](../../tools/backtest/src/backtest/result.py)
- [tools/README.md](../../tools/README.md)

## PR

[#27](https://github.com/DarkEB1/semi-systematic/pull/27)
