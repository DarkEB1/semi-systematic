"""variants: the same idea under different assumptions, side by side.

An assumption is something the idea does not choose: the level of trading costs, the borrow fee,
whether a decision fills at the same close or the next, whether dividends are booked. The
experiment re-runs the engine once per assumption and ``compare`` puts the runs in one table;
``break_even_cost`` says how much dearer trading could get before the run stops making money.

Variants of this kind are not candidates: the strategy took the same decisions in each, so they
do not enter the haircut of ``evaluate``. A change that alters the decisions (a parameter, a
universe, a signal) is a candidate and does (ADR-0014, ADR-0017).
"""

from __future__ import annotations

from collections.abc import Mapping

import numpy as np
import polars as pl

from backtest.metrics import metrics
from backtest.result import Result
from backtest.risk import _range, stationary_bootstrap

_SHOWN = (
    "total_return",
    "ann_return",
    "ann_vol",
    "sharpe",
    "max_drawdown",
    "turnover",
    "cost_drag",
)


def compare(
    results: Mapping[str, Result], *, base: str | None = None, periods_per_year: float = 252.0
) -> pl.DataFrame:
    """One row per run: ``variant``, seven figures of ``metrics``, and the change against ``base``.

    ``results`` maps a name to the ``Result`` of one run, for instance
    ``{"base": ..., "costs x2": ..., "fill next close": ...}``. ``base`` is the run the others
    are read against (the first by default). ``return_change`` and ``sharpe_change`` are the
    variant's ``ann_return`` and ``sharpe`` minus the base's. The rows keep the order given.
    """
    if not results:
        raise ValueError("compare: no results")
    base = next(iter(results)) if base is None else base
    if base not in results:
        raise ValueError(f"compare: base {base!r} is not among the results")
    rows = []
    for name, res in results.items():
        m = metrics(res, periods_per_year=periods_per_year)
        rows.append({"variant": name} | {key: m[key] for key in _SHOWN})
    table = pl.DataFrame(rows, schema={"variant": pl.String} | dict.fromkeys(_SHOWN, pl.Float64))
    ref = table.row(by_predicate=pl.col("variant") == base, named=True)
    return table.with_columns(
        return_change=pl.col("ann_return") - ref["ann_return"],
        sharpe_change=pl.col("sharpe") - ref["sharpe"],
    )


def break_even_cost(
    res: Result, *, paths: int = 2000, block: float = 21.0, seed: int = 0
) -> dict[str, float | str | None]:
    """The multiple of its costs at which the run makes nothing: ``multiple, lo, hi, note``.

    ``multiple`` is the P&L before costs over the costs paid, both summed over the run: at that
    many times the costs it was charged (trading costs and borrow fees together) the run ends
    flat. 1 means the costs took everything; 3 means trading could be three times as dear. It
    holds the positions fixed, so it is exact only for a strategy whose sizes do not depend on
    its NAV, and close otherwise. ``lo`` and ``hi`` are the range of the ratio over resampled
    histories (the stationary bootstrap of ``risk``).

    No figure when the run paid no costs. A multiple of zero or less means the run lost money
    before costs, and ``note`` says so.
    """
    cost = res.daily["cost"].to_numpy().astype(np.float64)
    gross = res.daily["pnl"].to_numpy().astype(np.float64) + cost
    out: dict[str, float | str | None] = {"multiple": None, "lo": None, "hi": None, "note": ""}
    if cost.sum() <= 0:
        return out | {"note": "the run paid no costs"}
    out["multiple"] = float(gross.sum() / cost.sum())
    if gross.sum() <= 0:
        out["note"] = "the run loses before costs"
    idx = stationary_bootstrap(cost.size, paths=paths, block=block, seed=seed)
    paid = cost[idx].sum(axis=1)
    draws = gross[idx].sum(axis=1)[paid > 0] / paid[paid > 0]
    if draws.size < 0.98 * paths:
        return out | {
            "note": "; ".join(filter(None, (str(out["note"]), "too few costly days: no range")))
        }
    out["lo"], out["hi"] = _range(draws)
    return out
