---
id: 2026-11-30-backtest-regimes
type: agent-log
title: "Performance by market regime in tools/backtest"
date: 2026-11-30
authors: [Claude]
owner: DarkEB1
status: draft
tags: [backtest, risk, infra]
related: [ADR-0017-backtest-risk-layer, 2026-11-30-backtest-breakdown, 2026-11-29-backtest-risk-core]
---

# Performance by market regime in tools/backtest

## Task

The regime table of the plan @DarkEB1 approved on 2026-11-29: how a run did in each market
regime. No skill or loop.

## Decisions with justification

- A new module `regimes.py` under ADR-0017 (returns in, a table out), so no new decision record.
  `by_regime` takes the daily returns and one label per day; the labels are the caller's. Three
  helpers build the common ones: `calendar_years`, `date_windows` (crisis periods the caller
  names) and `vol_regimes` (three groups of trailing volatility).
- The label of a day is applied to the return of the next day by default (`lag=1`), so a label
  computed at a close never meets that day's own return. A test shows the Sharpe a same-day
  label fakes. Calendar labels and windows set after the fact use `lag=0`; the docstrings say so.
- The tool defines no regime of its own beyond the three helpers. A market regime (rates, a
  benchmark's volatility, a risk-off indicator) needs data the tool does not have; the experiment
  passes it as labels.
- No tests and no ranges. A row counts its `episodes` (separate runs of consecutive days) and is
  noted "few episodes" under five, the count ADR-0017 uses for separate events. The plan ruled
  out "significant" claims: a regime with three episodes is three observations.
- A regime of constant returns (cash at a fixed rate) has zero volatility and no Sharpe; the
  rounding of a standard deviation is not risk. NaN labels are missing like None, and a window
  that ends before it starts is refused. These came out of the review of the PR.
- The worst drawdown is taken inside one episode and not joined across episodes: days between
  two episodes belong to another regime.
- The cut points of `vol_regimes` come from the whole sample; the docstring says the labels
  describe the past and are not a tradable rule. The 63-day window and the three groups are
  defaults of this tool.

## Summary

Done: `by_regime`, `calendar_years`, `date_windows`, `vol_regimes`, version 0.13.0, 10 tests,
README. Nothing was run on real data.

## Files touched

- [tools/backtest/src/backtest/regimes.py](../../tools/backtest/src/backtest/regimes.py)
- [tools/backtest/tests/test_regimes.py](../../tools/backtest/tests/test_regimes.py)
- [tools/backtest/src/backtest/__init__.py](../../tools/backtest/src/backtest/__init__.py)
- [tools/backtest/tests/test_import.py](../../tools/backtest/tests/test_import.py)
- [tools/backtest/pyproject.toml](../../tools/backtest/pyproject.toml)
- [tools/backtest/README.md](../../tools/backtest/README.md)
- [knowledge/INDEX.md](../INDEX.md)
- [uv.lock](../../uv.lock)

## Files relied on

- [knowledge/decisions/ADR-0017-backtest-risk-layer.md](../decisions/ADR-0017-backtest-risk-layer.md)
- [tools/backtest/src/backtest/risk.py](../../tools/backtest/src/backtest/risk.py)

## PR

[#34](https://github.com/DarkEB1/semi-systematic/pull/34)
