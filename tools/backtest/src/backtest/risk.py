"""risk: what a backtest's daily returns say about losses, each figure with a sampling range.

The functions take a series of simple daily returns (``Result.returns``, or any array) and never
touch the engine (ADR-0017). A loss is ``-return``. Every range is the 5th to 95th percentile of
the figure over resampled histories drawn with the stationary bootstrap (Politis and Romano 1994,
"The Stationary Bootstrap", JASA 89): blocks of random length, 21 days on average, so a run of bad
days stays together. A range is the spread of the estimate on histories like this one; it is not a
bound, and it is too narrow when volatility clusters over longer than a block. Record ``seed``,
``paths`` and ``block`` with the result.
"""

from __future__ import annotations

from collections.abc import Sequence
from statistics import NormalDist

import numpy as np
import numpy.typing as npt
import polars as pl

Array = npt.NDArray[np.float64]

FEW_EVENTS = 20  # fewer separate tail events than this: the figure is flagged
MIN_EVENTS = 5  # fewer than this: no figure is given
EVENT_GAP = 5  # tail days more than this many days apart are separate events
MIN_HORIZONS = 5  # a drawdown over a horizon is resampled only from a run this many times longer
ONE_DAY_VOL = 0.1  # one day holds more than this share of the squared deviations: flagged
ONE_DAY_KURTOSIS = 0.5  # one day holds more than this share of the fourth powers: flagged
AUTOCORRELATED = 0.1  # a first-lag autocorrelation larger than this in size: flagged
BEST_DAYS = 5  # the Sharpe ratio is also given without this many best days


def stationary_bootstrap(
    n: int, *, paths: int = 2000, block: float = 21.0, seed: int = 0
) -> npt.NDArray[np.int64]:
    """Row indices of ``paths`` resampled histories of length n, as a paths x n array.

    The stationary bootstrap of Politis and Romano (1994), with the circular wrap.
    Each history starts at a random day and continues with the next day (the last is followed
    by the first); at every step it jumps to a new random day with probability ``1 / block``.
    """
    if n < 1 or block < 1:
        raise ValueError("stationary_bootstrap: n and block must be at least 1")
    rng = np.random.default_rng(seed)
    jump = rng.random((paths, n)) < 1 / block
    jump[:, 0] = True
    step = np.arange(n)
    last = np.maximum.accumulate(np.where(jump, step, 0), axis=1)  # where the current block began
    start = np.take_along_axis(rng.integers(0, n, (paths, n)), last, axis=1)
    return (start + step - last) % n


def var_es(
    returns: npt.ArrayLike,
    levels: tuple[float, ...] = (0.95, 0.975, 0.99),
    *,
    paths: int = 2000,
    block: float = 21.0,
    seed: int = 0,
) -> pl.DataFrame:
    """One-day value at risk and expected shortfall of the losses, one row per confidence level.

    ``var`` is the empirical ``level`` quantile of the losses and ``es`` the mean of the worst
    ``1 - level`` share of days (Acerbi and Tasche 2002; the share is rounded up to whole days),
    both as fractions of NAV, with their ranges (``_lo``, ``_hi``). ``normal_var`` and ``normal_es`` are what a normal distribution with the
    same mean and volatility gives: a yardstick for how fat the tail is, never a risk figure.

    ``events`` counts the separate tail events behind the row: the losing days among that worst
    share that are more than 5 days apart. Under 20 the row is flagged in ``note``; under 5 it has no figure.
    Both thresholds are this tool's defaults (ADR-0017).
    """
    loss = -_finite(returns)
    mu, sd = float(loss.mean()), float(loss.std(ddof=1))
    resampled = loss[stationary_bootstrap(loss.size, paths=paths, block=block, seed=seed)]
    order = np.argsort(loss, kind="stable")
    rows = []
    for level in levels:
        k = max(1, int(np.ceil(round(loss.size * (1 - level), 9))))  # days in the worst share
        worst = order[-k:]
        events = _events(np.sort(worst[loss[worst] > 0]))
        z = NormalDist().inv_cdf(level)
        row: dict[str, float | int | str | None] = {
            "level": level,
            "var": None,
            "var_lo": None,
            "var_hi": None,
            "es": None,
            "es_lo": None,
            "es_hi": None,
            "normal_var": mu + sd * z,
            "normal_es": mu + sd * NormalDist().pdf(z) / (1 - level),
            "events": events,
            "note": "not enough data",
        }
        if events >= MIN_EVENTS:
            es = np.partition(resampled, -k, axis=1)[:, -k:].mean(axis=1)
            row |= {"var": float(np.quantile(loss, level)), "es": float(loss[worst].mean())}
            cut = np.quantile(resampled, level, axis=1)
            row |= dict(zip(("var_lo", "var_hi"), _range(cut), strict=True))
            row |= dict(zip(("es_lo", "es_hi"), _range(es), strict=True))
            row["note"] = "few tail events, read the range" if events < FEW_EVENTS else ""
        rows.append(row)
    return pl.DataFrame(rows, schema_overrides=dict.fromkeys(_FIGURES, pl.Float64))


def sharpe_range(
    returns: npt.ArrayLike,
    *,
    periods_per_year: float = 252.0,
    paths: int = 2000,
    block: float = 21.0,
    seed: int = 0,
) -> dict[str, float]:
    """The annualised Sharpe ratio of one pre-chosen strategy and its range (``lo``, ``hi``).

    A Sharpe ratio is an estimate with an error (Lo 2002, "The Statistics of Sharpe Ratios"); the
    range says how far it moves on histories like this one. It does not account for having chosen
    the strategy among several: that is ``evaluate``. Resampled histories with no volatility are
    left out; with no volatility at all, the three figures are NaN.
    """
    r = _finite(returns)
    resampled = r[stationary_bootstrap(r.size, paths=paths, block=block, seed=seed)]
    scale = float(np.sqrt(periods_per_year))
    sd = resampled.std(axis=1, ddof=1)
    if r.std(ddof=1) == 0 or not (sd > 0).any():
        return {"sharpe": np.nan, "lo": np.nan, "hi": np.nan}
    lo, hi = _range(resampled.mean(axis=1)[sd > 0] / sd[sd > 0] * scale)
    return {"sharpe": float(r.mean() / r.std(ddof=1)) * scale, "lo": lo, "hi": hi}


def drawdowns(
    returns: npt.ArrayLike, dates: Sequence[object] | None = None, *, top: int = 5
) -> pl.DataFrame:
    """The ``top`` deepest drawdowns: ``peak, trough, recovery, depth, days_down, days_to_recover``.

    A drawdown runs from the last day at a high of the compounded NAV to the day the high is
    regained. ``depth`` is the fall from peak to trough as a positive fraction. ``peak``, ``trough``
    and ``recovery`` are row positions, or the entries of ``dates`` when given; ``peak`` is null
    when the high is the starting capital, ``recovery`` when the run ends under water.
    The definition is the usual one (e.g. Magdon-Ismail and Atiya 2004, "Maximum Drawdown").
    """
    wealth = _wealth(_finite(returns)[None, :])[0]
    under = np.flatnonzero(wealth < np.maximum.accumulate(wealth))
    rows = []
    for run in np.split(under, np.flatnonzero(np.diff(under) > 1) + 1) if under.size else []:
        peak, end = int(run[0]) - 1, int(run[-1]) + 1
        trough = int(run[0]) + int(np.argmin(wealth[run]))
        recovered = end < wealth.size
        rows.append(
            {
                "peak": peak - 1 if peak else None,
                "trough": trough - 1,
                "recovery": end - 1 if recovered else None,
                "depth": float(1 - wealth[trough] / wealth[peak]),
                "days_down": trough - peak,
                "days_to_recover": end - trough if recovered else None,
            }
        )
    rows = sorted(rows, key=lambda row: -row["depth"])[:top]  # type: ignore[operator]
    table = pl.DataFrame(rows, schema=_DRAWDOWN)
    if dates is None:
        return table
    day = pl.Series(list(dates))
    return table.with_columns(day.gather(table[c]).alias(c) for c in ("peak", "trough", "recovery"))


def drawdown_risk(
    returns: npt.ArrayLike,
    *,
    horizon: int = 252,
    paths: int = 2000,
    block: float = 21.0,
    seed: int = 0,
) -> dict[str, float | None]:
    """The worst drawdown of the run, how typical it is, and the one to plan for.

    - ``max_drawdown``: the deepest fall from a high, as a positive fraction.
    - ``under_water``: the share of days spent below an earlier high.
    - ``percentile``: the share of resampled histories of the same length whose worst drawdown
      is no deeper. A low value says the losing days fell in a lucky order. It is a rough guide
      and not a probability; the histories keep the run's mean, so it does not detect tuning.
    - ``planning_median``, ``planning_p95``: the median and the 95th percentile of the worst
      drawdown over ``horizon`` days on histories resampled with the mean return set to zero,
      that is, if the edge were not there. None when the run is shorter than five horizons.

    The resampling is the stationary bootstrap (Politis and Romano 1994); it cannot produce a day
    worse than the worst day of the run. The zero mean and the five horizons are this tool's
    defaults, not from a source.
    """
    r = _finite(returns)
    idx = stationary_bootstrap(r.size, paths=paths, block=block, seed=seed)
    wealth = _wealth(r[None, :])[0]
    realised = float(_max_drawdown(r[None, :])[0])
    out: dict[str, float | None] = {
        "max_drawdown": realised,
        "under_water": float((wealth < np.maximum.accumulate(wealth))[1:].mean()),
        "percentile": float((_max_drawdown(r[idx]) <= realised).mean()),
        "planning_median": None,
        "planning_p95": None,
    }
    if r.size >= MIN_HORIZONS * horizon:
        flat = _max_drawdown((r - r.mean())[idx[:, :horizon]])
        out["planning_median"], out["planning_p95"] = map(float, np.quantile(flat, (0.5, 0.95)))
    return out


def shape(returns: npt.ArrayLike, *, periods_per_year: float = 252.0) -> pl.DataFrame:
    """The shape of the daily returns and what a single day does to it: ``statistic, value, note``.

    - ``mean``, ``vol``: per day. ``sharpe``: annualised. ``sharpe_ex_best``: the same without the
      five best days, to show whether the edge is a handful of days.
    - ``quantile_skew``: ``(q95 + q05 - 2 * median) / (q95 - q05)``, between -1 and 1 (Hinkley
      1975); negative when the bad days reach further than the good ones. ``tail_ratio``:
      ``q95 / -q05``, given when the two have opposite signs. Both use quantiles only, so one
      extreme day cannot set them.
    - ``skew``, ``excess_kurtosis``: the moment versions (Cont 2001, "Empirical properties of
      asset returns"). On a heavy tail they are set by the largest day and do not settle.
    - ``largest_day_share``: the largest squared deviation from the mean over their sum, the
      max-to-sum ratio of Embrechts, Kluppelberg and Mikosch (1997, section 6.2.6).
    - ``autocorrelation``: of the returns at one day's lag (Lo 2002 for its effect on the Sharpe).

    A note marks a figure to distrust: volatility and Sharpe when one day holds over 10% of the
    squared deviations, kurtosis when one day holds over half of the fourth powers, everything
    when the autocorrelation is beyond 0.1 either way (stale prices or look-ahead are the usual
    causes). The three thresholds and the five days are this tool's defaults, not from a source.
    A constant series has no shape: every ratio is NaN and no note is given.
    """
    r = _finite(returns)
    flat = float(np.ptp(r)) == 0  # a constant series has no shape; rounding must not invent one
    dev = np.zeros_like(r) if flat else r - r.mean()
    vol = 0.0 if flat else float(r.std(ddof=1))
    var = float((dev**2).mean())
    q05, q50, q95 = (float(q) for q in np.quantile(r, (0.05, 0.5, 0.95)))
    rest = np.sort(r)[:-BEST_DAYS]
    quiet = rest.size < 2 or float(np.ptp(rest)) == 0
    share2 = _ratio(float((dev**2).max()), float((dev**2).sum()))
    share4 = _ratio(float((dev**4).max()), float((dev**4).sum()))
    rho = _ratio(float((dev[1:] * dev[:-1]).sum()), float((dev**2).sum()))
    scale = float(np.sqrt(periods_per_year))
    rows = [
        ("mean", float(r.mean()), ""),
        ("vol", vol, ""),
        ("sharpe", _ratio(float(r.mean()), vol) * scale, ""),
        ("sharpe_ex_best", np.nan if quiet else float(rest.mean() / rest.std(ddof=1)) * scale, ""),
        ("quantile_skew", _ratio(q95 + q05 - 2 * q50, q95 - q05), ""),
        ("tail_ratio", q95 / -q05 if q05 < 0 < q95 else np.nan, ""),
        ("skew", _ratio(float((dev**3).mean()), var**1.5), ""),
        (
            "excess_kurtosis",
            _ratio(float((dev**4).mean()), var**2) - 3,
            "one day sets it, ignore it" if share4 > ONE_DAY_KURTOSIS else "",
        ),
        (
            "largest_day_share",
            share2,
            "volatility and Sharpe depend on single days" if share2 > ONE_DAY_VOL else "",
        ),
        (
            "autocorrelation",
            rho,
            "check for stale prices or look-ahead" if abs(rho) > AUTOCORRELATED else "",
        ),
    ]
    return pl.DataFrame(rows, schema=["statistic", "value", "note"], orient="row")


def worst_periods(
    returns: npt.ArrayLike,
    dates: Sequence[object] | None = None,
    *,
    windows: tuple[int, ...] = (1, 5, 21),
) -> pl.DataFrame:
    """The worst loss over any run of consecutive days, one row per window: ``days, loss, start, end``.

    ``loss`` is the compounded return over the worst ``days`` consecutive days, as a positive
    fraction (negative if no such run lost money). ``start`` and ``end`` are its first and last
    day, as row positions or as the entries of ``dates``. The windows overlap and count trading
    days, so they are not calendar weeks or months. A window longer than the run has no row.
    It is a plain minimum over the sample, with no estimator and no source behind it.
    """
    wealth = _wealth(_finite(returns)[None, :])[0]
    rows = []
    for days in windows:
        if not 1 <= days < wealth.size:
            continue
        with np.errstate(divide="ignore", invalid="ignore"):  # after a total loss NAV is zero
            over = wealth[days:] / wealth[:-days] - 1
        start = int(np.nanargmin(over))
        end = start + days - 1
        rows.append({"days": days, "loss": -float(over[start]), "start": start, "end": end})
    table = pl.DataFrame(rows, schema=_WORST)
    if dates is None:
        return table
    day = pl.Series(list(dates))
    return table.with_columns(day.gather(table[c]).alias(c) for c in ("start", "end"))


_FIGURES = ("var", "var_lo", "var_hi", "es", "es_lo", "es_hi")
_WORST = {"days": pl.Int64, "loss": pl.Float64, "start": pl.Int64, "end": pl.Int64}
_DRAWDOWN = {
    "peak": pl.Int64,
    "trough": pl.Int64,
    "recovery": pl.Int64,
    "depth": pl.Float64,
    "days_down": pl.Int64,
    "days_to_recover": pl.Int64,
}


def _wealth(r: Array) -> Array:
    """Compounded NAV of each row of returns, starting from 1 (the starting capital)."""
    return np.concatenate([np.ones((r.shape[0], 1)), np.cumprod(1 + r, axis=1)], axis=1)


def _max_drawdown(r: Array) -> Array:
    wealth = _wealth(r)
    return np.asarray((1 - wealth / np.maximum.accumulate(wealth, axis=1)).max(axis=1))


def _ratio(top: float, bottom: float) -> float:
    return top / bottom if bottom else float("nan")


def _finite(returns: npt.ArrayLike) -> Array:
    r = np.asarray(returns, dtype=np.float64)
    if r.ndim != 1 or r.size < 2 or not np.isfinite(r).all():
        raise ValueError("risk: returns must be one series of at least two finite numbers")
    return r


def _events(days: npt.NDArray[np.intp]) -> int:
    """How many groups ``days`` (sorted positions) form when a gap over EVENT_GAP splits them."""
    return int(days.size > 0) + int((np.diff(days) > EVENT_GAP).sum())


def _range(draws: Array) -> tuple[float, float]:
    lo, hi = np.quantile(draws, (0.05, 0.95))
    return float(lo), float(hi)
