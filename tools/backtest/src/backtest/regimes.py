"""regimes: how a run did in each market regime, for labels the caller supplies.

``by_regime`` takes the daily returns and one label per day and returns one row per label. The
labels are the caller's: a calendar, a volatility state, a list of crisis windows, anything an
experiment can date. Three helpers build the common ones. A label is what was known at that
day's close, so it is lagged by a day before it is matched to returns.

The table describes and never tests. Days inside a regime come in runs, and a regime seen in
three runs is three observations, however many days they hold: read ``episodes`` before
comparing two rows.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence

import numpy as np
import numpy.typing as npt
import polars as pl

from backtest.risk import MIN_EVENTS, _finite, _max_drawdown


def by_regime(
    returns: npt.ArrayLike,
    labels: Sequence[object],
    *,
    lag: int = 1,
    periods_per_year: float = 252.0,
) -> pl.DataFrame:
    """The run inside each regime, one row per label in order of first appearance.

    ``regime, days, share, episodes, total_return, mean_return, vol, sharpe, worst_day,
    worst_drawdown, note``. ``labels`` has one entry per day, all of one type; None or NaN
    leaves the day out. The label
    of day ``t`` is applied to the return of day ``t + lag``: with the default of 1 a label
    computed from data up to a close never meets the return of that same day. Use ``lag=0``
    only for labels fixed in advance, such as calendar years.

    - ``days``, ``share``: the days in the regime and their share of the labelled days.
      ``episodes``: the number of separate runs of consecutive days they form.
    - ``total_return``: compounded over the regime's days. ``mean_return``, ``vol``, ``sharpe``:
      annualised from those days alone.
    - ``worst_day``: the largest one-day loss, as a positive fraction. ``worst_drawdown``: the
      deepest fall from a high inside one episode; a fall that runs across two episodes is not
      joined up.
    - ``note``: "few episodes" under five of them, the count ADR-0017 uses for separate
      events; the figures are still given, since they describe and estimate nothing.
    """
    r = _finite(returns)
    if len(labels) != r.size or lag < 0:
        raise ValueError("by_regime: one label per day, and lag must not be negative")
    kept = max(r.size - lag, 0)
    given = [None if _missing(label) else label for label in labels[:kept]]
    shifted = [None] * (r.size - kept) + given
    names = list(dict.fromkeys(label for label in shifted if label is not None))
    labelled = sum(label is not None for label in shifted)
    rows = []
    for name in names:
        days = np.flatnonzero([label == name for label in shifted])
        runs = np.split(days, np.flatnonzero(np.diff(days) > 1) + 1)
        x = r[days]
        vol = float(x.std(ddof=1)) if x.size > 1 else float("nan")
        vol = 0.0 if np.ptp(x) == 0 and x.size > 1 else vol  # constant: rounding is not risk
        rows.append(
            {
                "regime": str(name),
                "days": int(x.size),
                "share": x.size / labelled,
                "episodes": len(runs),
                "total_return": float(np.prod(1 + x) - 1),
                "mean_return": float(x.mean() * periods_per_year),
                "vol": vol * float(np.sqrt(periods_per_year)),
                "sharpe": float(x.mean() / vol * np.sqrt(periods_per_year)) if vol > 0 else None,
                "worst_day": float(-x.min()),
                "worst_drawdown": max(float(_max_drawdown(r[run][None, :])[0]) for run in runs),
                "note": "few episodes" if len(runs) < MIN_EVENTS else "",
            }
        )
    return pl.DataFrame(rows, schema=_SCHEMA).fill_nan(None)


def calendar_years(dates: Sequence[object]) -> list[str]:
    """The year of each day as a label (``dates`` hold dates or datetimes). Use with ``lag=0``."""
    return [str(day.year) for day in dates]  # type: ignore[attr-defined]


def date_windows(
    dates: Sequence[object], windows: Mapping[str, tuple[object, object]], *, other: str = "other"
) -> list[str]:
    """The name of the first window that holds each day (both ends included), else ``other``.

    ``windows`` maps a name to ``(start, end)``, for instance the crisis periods an experiment
    wants to see apart. Windows set after the fact are not a forecast: use ``lag=0``, and read
    the row as "what the run did in that period", never as a signal. The days and the ends of
    the windows must be of one type (all dates, or all datetimes).
    """
    for name, (start, end) in windows.items():
        if start > end:  # type: ignore[operator]
            raise ValueError(f"date_windows: {name} ends before it starts")
    out = []
    for day in dates:
        hit = (name for name, (start, end) in windows.items() if start <= day <= end)  # type: ignore[operator]
        out.append(next(hit, other))
    return out


def vol_regimes(
    returns: npt.ArrayLike,
    *,
    window: int = 63,
    names: tuple[str, str, str] = ("calm", "normal", "turbulent"),
) -> list[str | None]:
    """A label per day from the volatility of the ``window`` days up to and including it.

    The trailing volatilities are cut at their terciles, which gives three equal groups unless
    many of them are equal (a series flat for a third of the sample or more: the flat days
    are all in the first group and a group can be empty). The first ``window - 1`` days
    have no label. Pass the returns of a benchmark for a market regime, or the run's own for
    "how does it do after its own turbulent stretches". The cut points come from the whole
    sample, so the labels describe the past and are not a rule one could have traded. The
    window of 63 days and the three groups are this tool's defaults.
    """
    r = _finite(returns)
    if not 2 <= window <= r.size:
        raise ValueError("vol_regimes: window must be between 2 and the number of days")
    trailing = np.lib.stride_tricks.sliding_window_view(r, window).std(axis=1, ddof=1)
    low, high = np.quantile(trailing, (1 / 3, 2 / 3))
    group = (trailing > low).astype(int) + (trailing > high).astype(int)
    return [None] * (window - 1) + [names[g] for g in group]


def _missing(label: object) -> bool:
    return label is None or (isinstance(label, float) and label != label)


_SCHEMA = {
    "regime": pl.String,
    "days": pl.Int64,
    "share": pl.Float64,
    "episodes": pl.Int64,
    "total_return": pl.Float64,
    "mean_return": pl.Float64,
    "vol": pl.Float64,
    "sharpe": pl.Float64,
    "worst_day": pl.Float64,
    "worst_drawdown": pl.Float64,
    "note": pl.String,
}
