---
id: 2026-11-30-backtest-tail-diagnostics
type: agent-log
title: "Diagnostic tables for the tail fit in tools/backtest"
date: 2026-11-30
authors: [Claude]
owner: DarkEB1
status: draft
tags: [backtest, risk, infra]
related: [ADR-0017-backtest-risk-layer, 2026-11-30-backtest-tail-checks, 2026-11-30-backtest-tail-fit]
---

# Diagnostic tables for the tail fit in tools/backtest

## Task

Last part of the tail section of the plan @DarkEB1 approved on 2026-11-29 (see
[2026-11-30-backtest-tail-checks](2026-11-30-backtest-tail-checks.md)): the three diagnostics of
a tail fit. No skill or loop.

## Decisions with justification

- One function, `tail_diagnostics`, in `tail_checks.py` under the rules of ADR-0017, so no new
  decision record. It returns four tables: the fit, the mean excess, the survival of the fitted
  days with the fitted curve, and the fitted against the observed quantiles.
- Tables and no figures: the plan has the experiment draw the figures, and the tool has no
  plotting dependency.
- The mean excess is given over the worst `2 * exceedances` days, so the reader sees both sides
  of the threshold the fit uses, down to five days per threshold. Both numbers are defaults of
  this tool.
- The mean excess has one row per distinct threshold, counting only the days strictly beyond
  it; tied losses (a stop level, rounded returns) otherwise repeat a threshold with too low a
  figure. This came out of the review of the PR.
- No ranges: the tables are for the eye. The note of `tail_fit` is carried in the fit table.

## Summary

Done: `tail_diagnostics`, version 0.11.0, 6 tests, README. With this the tail section of the plan
is complete (`tail_fit`, `tail_thresholds`, `tail_risk`, `future_worst`, `tail_stability`,
`tail_holdout`, `tail_diagnostics`). Nothing was run on real data.

## Files touched

- [tools/backtest/src/backtest/tail_checks.py](../../tools/backtest/src/backtest/tail_checks.py)
- [tools/backtest/src/backtest/tail_levels.py](../../tools/backtest/src/backtest/tail_levels.py)
- [tools/backtest/tests/test_tail_checks.py](../../tools/backtest/tests/test_tail_checks.py)
- [tools/backtest/src/backtest/__init__.py](../../tools/backtest/src/backtest/__init__.py)
- [tools/backtest/tests/test_import.py](../../tools/backtest/tests/test_import.py)
- [tools/backtest/pyproject.toml](../../tools/backtest/pyproject.toml)
- [tools/backtest/README.md](../../tools/backtest/README.md)
- [knowledge/INDEX.md](../INDEX.md)
- [uv.lock](../../uv.lock)

## Files relied on

- [knowledge/decisions/ADR-0017-backtest-risk-layer.md](../decisions/ADR-0017-backtest-risk-layer.md)
- [tools/backtest/src/backtest/tail.py](../../tools/backtest/src/backtest/tail.py)

## PR

[#32](https://github.com/DarkEB1/semi-systematic/pull/32)
