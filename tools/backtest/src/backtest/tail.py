"""tail: how heavy the loss tail of a backtest is, from the losses beyond a high threshold.

The peaks-over-threshold method (Embrechts, Kluppelberg and Mikosch 1997, "Modelling Extremal
Events", sections 6.4 and 6.5; McNeil and Frey 2000): the excesses of the losses over a high
threshold follow a generalised Pareto distribution with shape ``xi`` and scale ``beta``. ``xi``
sets how fast losses grow beyond the data: 0 is an exponential tail, 0.25 a tail like a Student
t with 4 degrees of freedom, and from 0.5 the variance is infinite.

The fit is unconditional: volatility is not filtered out first, so a calm stretch and a
turbulent one are pooled. The functions follow the rules of the risk layer (ADR-0017): returns
in, a range from the stationary bootstrap, and no figure without enough separate tail events.
"""

from __future__ import annotations

import numpy as np
import numpy.typing as npt
import polars as pl
from scipy.optimize import minimize

from backtest.risk import FEW_EVENTS, MIN_EVENTS, _events, _finite, _range, stationary_bootstrap

Array = npt.NDArray[np.float64]


def gpd_fit(excess: npt.ArrayLike) -> tuple[float, float]:
    """Maximum-likelihood ``(xi, beta)`` of a generalised Pareto distribution for ``excess``.

    ``excess`` holds the amounts by which losses exceed the threshold (zero or more, not all
    zero). The search starts from the probability-weighted moments of Hosking and Wallis (1987).
    """
    x = np.sort(np.asarray(excess, dtype=np.float64))
    if x.ndim != 1 or x.size < 2 or x[0] < 0 or x[-1] <= 0 or not np.isfinite(x).all():
        raise ValueError("gpd_fit: excess must be at least two finite numbers >= 0, not all zero")
    a0 = float(x.mean())
    a1 = float((x * (1 - (np.arange(1, x.size + 1) - 0.35) / x.size)).mean())
    xi0 = float(np.clip(2 - a0 / (a0 - 2 * a1), -0.4, 0.9)) if a0 > 2 * a1 else 0.1

    def nll(p: Array) -> float:
        xi, beta = float(p[0]), float(np.exp(p[1]))
        if abs(xi) < 1e-9:
            return float(x.size * p[1] + x.sum() / beta)
        z = 1 + xi * x / beta
        if z[0] <= 0 or z[-1] <= 0:
            return float("inf")
        return float(x.size * p[1] + (1 + 1 / xi) * np.log(z).sum())

    start = np.array([xi0, np.log(a0 * (1 - xi0))])
    best = minimize(nll, start, method="Nelder-Mead", options={"xatol": 1e-6, "fatol": 1e-9})
    return float(best.x[0]), float(np.exp(best.x[1]))


def tail_fit(
    returns: npt.ArrayLike,
    *,
    share: float = 0.10,
    paths: int = 2000,
    block: float = 21.0,
    seed: int = 0,
) -> dict[str, float | int | str | None]:
    """The tail shape of the losses, fitted to the worst ``share`` of days.

    - ``threshold``: the loss the fitted days exceed. ``exceedances``: how many days. ``events``:
      how many separate events they form (days more than 5 apart).
    - ``xi``, ``beta``: the fitted shape and scale, with the range of ``xi`` (``xi_lo``,
      ``xi_hi``) over ``paths`` resampled histories, each with its own threshold and fit.
    - ``hill``: the Hill (1975) estimate of ``xi`` on the same days, as a cross-check. It only
      suits ``xi > 0`` and it is biased upwards when the threshold is too low; a wide gap to
      ``xi`` says the threshold matters, so read ``tail_thresholds``.

    Under 5 events there is no fit ("not enough data"); under 20 the note flags it. No fit either
    when the threshold is not a loss. The 90th percentile threshold follows McNeil and Frey
    (2000). The range refits every history, which takes a few seconds on a 20-year run.
    """
    loss = -_finite(returns)
    k = max(2, int(np.ceil(round(loss.size * share, 9))))
    order = np.argsort(loss, kind="stable")
    out: dict[str, float | int | str | None] = {
        "threshold": None,
        "exceedances": 0,
        "events": 0,
        "xi": None,
        "xi_lo": None,
        "xi_hi": None,
        "beta": None,
        "hill": None,
        "note": "not enough data",
    }
    if k >= loss.size or loss[order[-k - 1]] <= 0 or loss[order[-1]] == loss[order[-k - 1]]:
        return out
    events = _events(np.sort(order[-k:]))
    out |= {"threshold": float(loss[order[-k - 1]]), "exceedances": k, "events": events}
    if events < MIN_EVENTS:
        return out
    xi, beta, hill = _fit(loss[order], k)
    draws = []
    for idx in stationary_bootstrap(loss.size, paths=paths, block=block, seed=seed):
        resampled = np.sort(loss[idx])
        if resampled[-k - 1] > 0 and resampled[-1] > resampled[-k - 1]:
            draws.append(_fit(resampled, k)[0])
    lo, hi = _range(np.array(draws)) if draws else (None, None)
    note = "few tail events, read the range" if events < FEW_EVENTS else ""
    return out | {"xi": xi, "xi_lo": lo, "xi_hi": hi, "beta": beta, "hill": hill, "note": note}


def tail_thresholds(
    returns: npt.ArrayLike, counts: tuple[int, ...] = (25, 50, 100, 150, 200, 300)
) -> pl.DataFrame:
    """The tail fit repeated at several numbers of exceedances: ``exceedances, threshold, xi, beta, hill``.

    The choice of threshold can move ``xi`` more than sampling error does (Coles 2001, "An
    Introduction to Statistical Modeling of Extreme Values", section 4.3). A shape that is
    stable across the rows can be trusted; one that drifts cannot, whatever its range says.
    A count that the run cannot support (no losses that deep) has no row.
    """
    loss = np.sort(-_finite(returns))
    rows = []
    for k in counts:
        if not 2 <= k < loss.size or loss[-k - 1] <= 0 or loss[-1] == loss[-k - 1]:
            continue
        xi, beta, hill = _fit(loss, k)
        rows.append((k, float(loss[-k - 1]), xi, beta, hill))
    schema = {
        "exceedances": pl.Int64,
        "threshold": pl.Float64,
        "xi": pl.Float64,
        "beta": pl.Float64,
        "hill": pl.Float64,
    }
    return pl.DataFrame(rows, schema=schema, orient="row")


def _fit(ordered: Array, k: int) -> tuple[float, float, float]:
    """``(xi, beta, hill)`` from the ``k`` largest of losses sorted ascending; needs a positive threshold."""
    threshold = ordered[-k - 1]
    xi, beta = gpd_fit(ordered[-k:] - threshold)
    return xi, beta, float(np.log(ordered[-k:] / threshold).mean())
