---
id: 2026-11-30-backtest-variants
type: agent-log
title: "Runs under different assumptions side by side in tools/backtest"
date: 2026-11-30
authors: [Claude]
owner: DarkEB1
status: draft
tags: [backtest, risk, infra]
related: [ADR-0017-backtest-risk-layer, ADR-0014-backtest-engine, 2026-11-30-backtest-regimes]
---

# Runs under different assumptions side by side in tools/backtest

## Task

The variant comparison of the plan @DarkEB1 approved on 2026-11-29: how an idea does under
different assumptions. No skill or loop.

## Decisions with justification

- A new module `variants.py` under ADR-0017, so no new decision record: `compare` (one row per
  run) and `break_even_cost` (the multiple of its costs at which a run ends flat, with a range).
- The tool does not re-run anything. The experiment runs the engine once per assumption (cost
  level, borrow fee, `delay` 0 or 1, dividends in or out of the market) and passes the results by
  name. A sweep function inside the tool would have to know how each experiment builds its
  strategy, market and cost model; three lines in the experiment do it.
- `break_even_cost` is the P&L before costs over the costs paid. It needs no re-run and it is
  exact when sizes do not depend on NAV; a test re-runs the engine at the multiple and finds a
  flat run. For a run sized from its NAV it is a first reading only: the reviewer measured 4.58
  reported against 3.28 true on one `run_weights` case, and 4 to 5% low on three others. The
  docstring and README say so and tell the reader to re-run at the multiple.
- Its range is the stationary bootstrap of the days, under the 98% rule of the tail fit: no
  range when too few resampled histories hold a costly day.
- The module docstring and the README say that these runs are stress tests and stay out of the
  haircut of `evaluate` only if the reported assumption was fixed before the runs; picked by
  result, they are candidates (ADR-0014). The plan drew the line at "anything that changes
  positions"; the condition is the reviewer's correction, since a later fill also changes them.
  (minor) for the next minutes: no decision record states this rule.
- A range from under 20 days with a cost is noted "few costly days".

## Summary

Done: `compare`, `break_even_cost`, version 0.14.0, 7 tests, README. Nothing was run on real
data.

## Files touched

- [tools/backtest/src/backtest/variants.py](../../tools/backtest/src/backtest/variants.py)
- [tools/backtest/tests/test_variants.py](../../tools/backtest/tests/test_variants.py)
- [tools/backtest/src/backtest/__init__.py](../../tools/backtest/src/backtest/__init__.py)
- [tools/backtest/tests/test_import.py](../../tools/backtest/tests/test_import.py)
- [tools/backtest/pyproject.toml](../../tools/backtest/pyproject.toml)
- [tools/backtest/README.md](../../tools/backtest/README.md)
- [knowledge/INDEX.md](../INDEX.md)
- [uv.lock](../../uv.lock)

## Files relied on

- [knowledge/decisions/ADR-0017-backtest-risk-layer.md](../decisions/ADR-0017-backtest-risk-layer.md)
- [knowledge/decisions/ADR-0014-backtest-engine.md](../decisions/ADR-0014-backtest-engine.md)
- [tools/backtest/src/backtest/metrics.py](../../tools/backtest/src/backtest/metrics.py)
- [tools/backtest/src/backtest/risk.py](../../tools/backtest/src/backtest/risk.py)
- [tools/backtest/src/backtest/engine.py](../../tools/backtest/src/backtest/engine.py)

## PR

[#35](https://github.com/DarkEB1/semi-systematic/pull/35)
