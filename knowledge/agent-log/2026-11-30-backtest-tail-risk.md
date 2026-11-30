---
id: 2026-11-30-backtest-tail-risk
type: agent-log
title: "Tail value at risk and the future worst day in tools/backtest"
date: 2026-11-30
authors: [Claude]
owner: DarkEB1
status: draft
tags: [backtest, risk, infra]
related: [ADR-0017-backtest-risk-layer, 2026-11-30-backtest-tail-fit, 2026-11-29-backtest-risk-core]
---

# Tail value at risk and the future worst day in tools/backtest

## Task

Second part of the tail section of the plan @DarkEB1 approved on 2026-11-29 (see
[2026-11-30-backtest-tail-fit](2026-11-30-backtest-tail-fit.md)): the risk figures that follow
from the tail fit. No skill or loop.

## Decisions with justification

- Two functions in a new module `tail_levels.py` under the rules of ADR-0017, so no new decision
  record (`tail.py` would have passed the 400-line cap): `tail_risk`
  (value at risk and expected shortfall at 97.5%, 99% and 99.9%) and `future_worst` (the worst
  day of the next year). Both reuse the fit, the notes and the gates of `tail_fit`.
- The empirical and normal columns of `tail_risk` are the figures of `var_es`, so its rule of
  five events applies to them too.
- Two reference columns give the value at risk with the shape fixed at 0.25 and 0.33 and only
  the scale fitted. A fitted shape is uncertain and reads low when volatility clusters; the
  review of the plan asked for a conservative figure beside the fitted one. The two values are a
  default of this tool (tails like a Student t with 4 and 3 degrees of freedom).
- No fitted figure for an event rarer than once in ten times the length of the run, nor for a
  level inside the threshold. The factor of ten is a default of this tool.
- `future_worst` gives `horizon / (n + horizon)` as the chance of a new worst day, which needs
  no model, beside the model-based median and 95th percentile of the largest loss.
- Measured before the PR, on 40 samples of 5000 independent Student t(4) days: the mean fitted
  value at risk was within 1.2% of the truth at all three levels, and the range covered the truth
  95%, 85% and 80% of the time at 97.5%, 99% and 99.9%. The docstring says the ranges under-cover
  at the far levels.
- A level exactly at the threshold or at the reach is decided after rounding, a reference shape
  outside the limits of the fit and a horizon under one day are refused. These came out of the
  review of the PR.

## Summary

Done: `tail_risk`, `future_worst`, version 0.9.0, 15 tests, README. The tests use samples with a
known tail and a direct simulation. Nothing was run on real data.

## Files touched

- [tools/backtest/src/backtest/tail.py](../../tools/backtest/src/backtest/tail.py)
- [tools/backtest/src/backtest/tail_levels.py](../../tools/backtest/src/backtest/tail_levels.py)
- [tools/backtest/tests/test_tail.py](../../tools/backtest/tests/test_tail.py)
- [tools/backtest/src/backtest/__init__.py](../../tools/backtest/src/backtest/__init__.py)
- [tools/backtest/tests/test_import.py](../../tools/backtest/tests/test_import.py)
- [tools/backtest/pyproject.toml](../../tools/backtest/pyproject.toml)
- [tools/backtest/README.md](../../tools/backtest/README.md)
- [knowledge/INDEX.md](../INDEX.md)
- [uv.lock](../../uv.lock)

## Files relied on

- [knowledge/decisions/ADR-0017-backtest-risk-layer.md](../decisions/ADR-0017-backtest-risk-layer.md)
- [tools/backtest/src/backtest/risk.py](../../tools/backtest/src/backtest/risk.py)
- [knowledge/agent-log/2026-11-30-backtest-tail-fit.md](2026-11-30-backtest-tail-fit.md)

## PR

[#30](https://github.com/DarkEB1/semi-systematic/pull/30)
