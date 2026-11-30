"""variants: the same idea under different assumptions, side by side.

An assumption is something the idea does not choose: the level of trading costs, the borrow fee,
whether a decision fills at the same close or the next, whether dividends are booked. The
experiment re-runs the engine once per assumption and ``compare`` puts the runs in one table;
``break_even_cost`` says how many times its costs a run could bear before it stops making money.

Runs of this kind are stress tests of one idea and not candidates, so they do not enter the
haircut of ``evaluate``, on one condition: the assumption reported as the result was fixed before
the runs. If the run to report is picked among them by its result, they are candidates like any
other (ADR-0014). A change of parameter, universe or signal is always a candidate.
"""

from __future__ import annotations

from collections.abc import Mapping

import numpy as np
import polars as pl

from backtest.metrics import metrics
from backtest.result import Result
from backtest.risk import FEW_EVENTS, _range, stationary_bootstrap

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
    Each run is annualised over its own days, so compare runs of the same period.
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
    flat. 1 means the costs took everything; 3 means every cost could be three times as large.
    ``lo`` and ``hi`` are the range of the ratio over resampled histories (the stationary
    bootstrap of ``risk``).

    It holds the positions fixed. That is exact for a strategy whose sizes do not depend on its
    NAV. For one sized from its NAV (target weights) it is a first reading only: dearer costs
    shrink the NAV and every later position with it, and the true level can be tens of percent
    away in either direction. Re-run at the multiple to check it.

    No figure when the run paid no costs. A multiple of zero or less means the run lost money
    before costs, and ``note`` says so. Under 20 days with a cost the range mostly shows how
    often those days are redrawn, and ``note`` says "few costly days".
    """
    cost = res.daily["cost"].to_numpy().astype(np.float64)
    gross = res.daily["pnl"].to_numpy().astype(np.float64) + cost
    out: dict[str, float | str | None] = {"multiple": None, "lo": None, "hi": None, "note": ""}
    if cost.sum() <= 0:
        return out | {"note": "the run paid no costs"}
    out["multiple"] = float(gross.sum() / cost.sum())
    lost = ["the run loses before costs"] if gross.sum() <= 0 else []
    notes = lost + (["few costly days"] if (cost > 0).sum() < FEW_EVENTS else [])
    idx = stationary_bootstrap(cost.size, paths=paths, block=block, seed=seed)
    paid = cost[idx].sum(axis=1)
    draws = gross[idx].sum(axis=1)[paid > 0] / paid[paid > 0]
    if draws.size < 0.98 * paths:
        return out | {"note": "; ".join([*lost, "too few costly days: no range"])}
    out["lo"], out["hi"] = _range(draws)
    return out | {"note": "; ".join(notes)}
