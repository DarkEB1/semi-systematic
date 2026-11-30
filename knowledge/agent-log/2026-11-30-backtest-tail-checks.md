---
id: 2026-11-30-backtest-tail-checks
type: agent-log
title: "Checks on the tail fit in tools/backtest"
date: 2026-11-30
authors: [Claude]
owner: DarkEB1
status: draft
tags: [backtest, risk, infra]
related: [ADR-0017-backtest-risk-layer, 2026-11-30-backtest-tail-risk, 2026-11-30-backtest-tail-fit]
---

# Checks on the tail fit in tools/backtest

## Task

Third part of the tail section of the plan @DarkEB1 approved on 2026-11-29 (see
[2026-11-30-backtest-tail-risk](2026-11-30-backtest-tail-risk.md)): the checks that say whether
the tail fit can be trusted on a run. No skill or loop.

## Decisions with justification

- Two functions in a new module `tail_checks.py` under the rules of ADR-0017, so no new decision
  record: `tail_stability` (the tail in consecutive parts of the run) and `tail_holdout` (a fit on
  the first part, breaches counted on the rest).
- `tail_stability` splits by position into equal parts, two by default, and takes no calendar.
  It counts the days beyond the threshold of the whole run in each part and fits each part alone.
- Neither function calls anything significant. `tail_holdout` gives the binomial chance of at
  least as many breaches for independent days, and its docstring says breaches cluster, so the
  figure overstates the evidence. The plan ruled out "significant" claims.
- No bootstrap in either: they are checks on the fit and reuse its gates through `tail_fit` and
  `tail_risk`. Their notes are carried over without the parts about ranges, so a figure from
  under 20 events stays flagged and a missing one says why (a fix from the review of the PR).
- Left for the last part of the tail section: the three diagnostic tables (mean excess, log-log
  survival, quantiles against the fit).

## Summary

Done: `tail_stability`, `tail_holdout`, version 0.10.0, 11 tests, README. The tests use series
built by hand and simulated ones with a change of regime. Nothing was run on real data.

## Files touched

- [tools/backtest/src/backtest/tail_checks.py](../../tools/backtest/src/backtest/tail_checks.py)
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
- [tools/backtest/src/backtest/tail_levels.py](../../tools/backtest/src/backtest/tail_levels.py)

## PR

[#31](https://github.com/DarkEB1/semi-systematic/pull/31)
