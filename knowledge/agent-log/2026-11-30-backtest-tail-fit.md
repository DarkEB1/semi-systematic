---
id: 2026-11-30-backtest-tail-fit
type: agent-log
title: "Tail-shape fit in tools/backtest"
date: 2026-11-30
authors: [Claude]
owner: DarkEB1
status: draft
tags: [backtest, risk, infra]
related: [ADR-0017-backtest-risk-layer, 2026-11-30-backtest-shape, 2026-11-29-backtest-risk-core]
---

# Tail-shape fit in tools/backtest

## Task

First part of the tail section of the plan @DarkEB1 approved on 2026-11-29 (see
[2026-11-29-backtest-risk-core](2026-11-29-backtest-risk-core.md)): fit the shape of the loss
tail. No skill or loop.

## Decisions with justification

- A new module `tail.py` under the rules of ADR-0017, so no new decision record: `risk.py` is
  near the 400-line cap and the tail section will grow. It reuses the bootstrap and the event
  count of `risk.py`.
- `scipy` is declared in the tool's `pyproject.toml`, as ADR-0017 foresaw for the first function
  that needs an optimiser, and as @DarkEB1 chose on 2026-11-29. It was already in the lock.
- The fit is my own likelihood with a Nelder-Mead search instead of `scipy.stats.genpareto.fit`:
  the range refits 2000 histories and the scipy fit is too slow for that. A test checks the two
  agree.
- Threshold at the 90th percentile of the losses (McNeil and Frey 2000). The threshold table is
  indexed by the number of exceedances, since that number sets the sampling error.
- The Hill estimate is a cross-check and has no range of its own.
- The search keeps `xi` between -0.5 and 2. Under -0.5 the likelihood has no regular maximum
  (Smith 1985) and the optimiser returned arbitrary values on capped losses; a fit that ends at
  either limit gives no figure and a note. The note does not assert a ceiling: on a short run
  (under about 30 tail days, mostly for thin tails) an uncapped sample can reach -0.5 too, and the upper limit is
  reached when many fitted days equal the threshold. Resampled histories fitted at a limit do
  not count towards the range, and a range is given only when they are under 2% of all, so an
  end of the range is never far from the percentile it claims. No figure either when more than
  5% of the fitted days equal the threshold: tied days pull `xi` up well before the search
  reaches a limit. The upper limit, the 5% and the 2% are defaults of this tool. They came out of
  the review of the PR, as did a starting point the largest excess is always possible under.
- `tail_thresholds` counts events and applies the same gates as `tail_fit`.
- A day counts as tied when its excess is under a millionth of the largest one, so a stop level
  computed from prices is still found.
- Known and left as is: a stop level just under the threshold can widen the upper end of the
  range through resampled histories, and returns rounded to a tenth of the daily volatility or
  coarser read slightly low when they pass the tie rule.
- The fit is unconditional. Filtering volatility first is on the "available later" list of the
  plan; the docstring and the README state the limit.
- Left for the next parts: VaR and expected shortfall from the fit, the future worst day, the
  stability checks and the diagnostics.

## Summary

Done: `gpd_fit`, `tail_fit`, `tail_thresholds`, version 0.8.0, `scipy` declared, 20 tests,
README. The tests use samples with a known tail shape. Nothing was run on real data.

## Files touched

- [tools/backtest/src/backtest/tail.py](../../tools/backtest/src/backtest/tail.py)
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
- [tools/README.md](../../tools/README.md)

## PR

[#29](https://github.com/DarkEB1/semi-systematic/pull/29)
