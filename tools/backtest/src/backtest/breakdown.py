"""breakdown: which positions and which causes made the losses of a run, and how exposed it was.

The functions read a finished ``Result`` (ADR-0017) and only rearrange what the engine recorded:
the day's P&L split by instrument and cause (``Result.pnl``), the positions and the daily
exposure. There is no estimate in them, so there is no range and no source to cite. Every
amount is a fraction of NAV.
"""

from __future__ import annotations

import polars as pl

from backtest.result import Result
from backtest.risk import drawdowns

CAUSES = ("price", "cashflow", "cost", "pnl")


def worst_days(res: Result, *, top: int = 10) -> pl.DataFrame:
    """The ``top`` worst losing days, split: ``date, day_return, instrument, price, cashflow, cost, pnl``.

    One row per instrument that had P&L on the day, the largest loser first. The four amounts
    are fractions of the NAV at the previous close, so ``pnl`` summed over a day is
    ``day_return``. ``price`` is the move of the position, ``cashflow`` what the instrument paid
    or received (dividends, carry) and ``cost`` what the cost model charged: the trading cost
    and the fee for borrowing a short. A run with fewer than ``top`` losing days lists them all.
    """
    if top < 0:
        raise ValueError("worst_days: top must not be negative")
    base = res.daily["nav"].shift(1).fill_null(res.capital).alias("base")
    days = (
        res.daily.select("date", base, res.returns.alias("day_return"))
        .filter(pl.col("day_return") < 0)
        .sort("day_return", "date")
        .head(top)
    )
    return (
        days.join(res.pnl, on="date")
        .with_columns(pl.col(c) / pl.col("base") for c in CAUSES)
        .sort("day_return", "date", "pnl")
        .drop("base")
    )


def drawdown_breakdown(res: Result, *, top: int = 5) -> pl.DataFrame:
    """The ``top`` deepest drawdowns, split by instrument and cause.

    ``rank, peak, trough, depth, instrument, price, cashflow, cost, pnl``: the P&L of each
    instrument from the day after the peak to the trough, as a fraction of the NAV at the peak,
    the largest loser first. ``pnl`` summed over a drawdown is minus its ``depth``. The episodes
    are those of ``drawdowns``; ``peak`` is null when the high was the starting capital.
    """
    dates, nav = res.daily["date"], res.daily["nav"]
    parts = []
    episodes = drawdowns(res.returns.to_numpy(), top=top)
    for rank, (peak, trough, _, depth, _, _) in enumerate(episodes.rows(), start=1):
        first = 0 if peak is None else peak + 1
        base = res.capital if peak is None else nav[peak]
        split = (
            res.pnl.filter(pl.col("date").is_between(dates[first], dates[trough]))
            .group_by("instrument")
            .agg(pl.col(c).sum() / base for c in CAUSES)
            .sort("pnl", "instrument")
        )
        parts.append(
            split.select(
                pl.lit(rank).alias("rank"),
                pl.lit(None if peak is None else dates[peak], dtype=dates.dtype).alias("peak"),
                pl.lit(dates[trough], dtype=dates.dtype).alias("trough"),
                pl.lit(depth).alias("depth"),
                pl.all(),
            )
        )
    schema = {"rank": pl.Int32, "peak": dates.dtype, "trough": dates.dtype, "depth": pl.Float64}
    schema |= {"instrument": pl.String} | dict.fromkeys(CAUSES, pl.Float64)
    return pl.concat(parts).cast(schema) if parts else pl.DataFrame(schema=schema)  # type: ignore[arg-type]


def exposure(res: Result) -> dict[str, object]:
    """How much of the NAV was at work, and how much of it in one name.

    - ``mean_gross``, ``max_gross``: the unsigned exposure over NAV (leverage). ``mean_net``,
      ``min_net``, ``max_net``: the signed one. ``time_in_market``: the share of days with a
      position.
    - ``largest_long``, ``largest_short``: the largest weight of one instrument on any day, as
      a positive fraction of that day's NAV, with its ``_instrument`` and ``_date``. An adverse
      move of ``x`` on that position loses ``x`` times the weight. A long cannot lose more than
      its weight; a short can: a doubling of the price loses the whole weight, and a short
      squeeze is not in a sample that did not have one. Long and short go by the sign of
      the position's value, which for a currency pair quoted against the book's own
      currency is the opposite of the sign ``net`` gives it.
    - ``top_instrument``, ``top_share``: the instrument with the largest total P&L in absolute
      value, and that value over the sum of the absolute P&L of all instruments: 1 when one
      name made the whole result.

    Days whose NAV is zero or negative are left out.
    """
    daily = res.daily.filter(pl.col("nav") > 0)
    gross, net = daily["gross"] / daily["nav"], daily["net"] / daily["nav"]
    weights = res.positions.join(daily.select("date", "nav"), on="date").with_columns(
        weight=pl.col("value") / pl.col("nav")
    )
    out: dict[str, object] = {
        "mean_gross": gross.mean(),
        "max_gross": gross.max(),
        "mean_net": net.mean(),
        "min_net": net.min(),
        "max_net": net.max(),
        "time_in_market": (daily["gross"] > 0).mean(),
    }
    for name, sign in (("largest_long", 1), ("largest_short", -1)):
        side = weights.filter(pl.col("weight") * sign > 0).sort(
            pl.col("weight") * sign, "date", descending=[True, False]
        )
        row = side.row(0, named=True) if side.height else {}
        out[name] = abs(row["weight"]) if row else None
        out[f"{name}_instrument"] = row.get("instrument")
        out[f"{name}_date"] = row.get("date")
    totals = res.attribution().with_columns(size=pl.col("pnl").abs()).sort("size", descending=True)
    made = totals.height > 0 and totals["size"].sum() > 0
    out["top_instrument"] = totals["instrument"][0] if made else None
    out["top_share"] = float(totals["size"][0] / totals["size"].sum()) if made else None
    return out
