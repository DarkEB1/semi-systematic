---
id: 2026-11-29-yahoo-ingest-live-bar
type: agent-log
title: "Fix the yahoo ingest blocked since 2026-11-10 by stored weekend live bars"
date: 2026-11-29
authors: [Claude]
owner: DarkEB1
status: draft
tags: [data-quality, infra, vendor]
related: []
---

# Fix the yahoo ingest blocked since 2026-11-10 by stored weekend live bars

## Task

@DarkEB1 asked to diagnose, then fix, the failing `ingest (yahoo)` job. No skill or loop.

## Decisions with justification

- Root cause, from a read-only diff of the stored partition against a fresh fetch: the run of
  Saturday 2026-11-07 (the first Saturday run) stored Yahoo's live bar, stamped at fetch time, for
  USDCNY, USDIDR, USDINR, USDJPY and USDZAR as bars dated 2026-11-07. Yahoo withdrew them, and
  `check_history` has refused every replacement of `year=2026/month=11` since ("5 stored rows
  missing"). The other five sources were never affected.
- `normalise` keeps only bars stamped at exchange midnight: over the 400-day lookback all 4,523
  bars are at midnight except the live ones, and none of the midnight bars falls on a weekend.
  Ruled out dropping weekend dates only: a weekday live bar is just as provisional, and
  `lag_days: 1` never needed it.
- `check_history` ignores stored weekend rows, so the next scheduled run repairs the partition by
  itself. Ruled out deleting the object by hand with the ingest key: a manual step on `raw/`.
- Bug fix, no new convention: no ADR.

## Summary

Done: the fix and two regression tests. Checked against the bucket read-only: with the fix, a
fresh fetch passes `check_history` on every stored partition. The gap from 2026-11-09 fills on the
next run (default lookback 400 days); nothing was written to `raw/` by hand.

Not done: the gotcha line in `catalog/datasets/prices_daily.md` still says Yahoo "repeats the live
bar for the current day"; the live bar is now dropped. The file is in the data-layer CODEOWNERS
block, so it is left to its owner.

## Files touched

- [src/quant/ingest/yahoo.py](../../src/quant/ingest/yahoo.py)
- [tests/test_ingest_yahoo.py](../../tests/test_ingest_yahoo.py)

## Files relied on

- [.github/workflows/ingest.yml](../../.github/workflows/ingest.yml)
- [catalog/datasets/prices_daily.md](../../catalog/datasets/prices_daily.md)
- [catalog/reference/universe.csv](../../catalog/reference/universe.csv)
- [src/quant/datahealth.py](../../src/quant/datahealth.py)
- [src/quant/AGENTS.md](../../src/quant/AGENTS.md)
- [tests/fixtures/yahoo_chart_bst.json](../../tests/fixtures/yahoo_chart_bst.json)

## PR

[#22](https://github.com/DarkEB1/semi-systematic/pull/22)
