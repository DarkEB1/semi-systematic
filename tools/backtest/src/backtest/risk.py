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

from statistics import NormalDist

import numpy as np
import numpy.typing as npt
import polars as pl

Array = npt.NDArray[np.float64]

FEW_EVENTS = 20  # fewer separate tail events than this: the figure is flagged
MIN_EVENTS = 5  # fewer than this: no figure is given
EVENT_GAP = 5  # tail days more than this many days apart are separate events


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


_FIGURES = ("var", "var_lo", "var_hi", "es", "es_lo", "es_hi")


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
