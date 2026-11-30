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

from backtest.risk import (
    FEW_EVENTS,
    MIN_EVENTS,
    _events,
    _finite,
    _range,
    stationary_bootstrap,
)

Array = npt.NDArray[np.float64]

XI_FLOOR = -0.5  # below this the likelihood fit is not regular (Smith 1985); the search stops here
XI_CEILING = 2.0  # from 1 the mean loss is infinite; beyond this the search is chasing ties
MIN_PATHS = 0.98  # a range needs this share of the resampled histories to give a fit
MAX_TIED = 0.05  # more than this share of the fitted days equal to the threshold: no fit

_AT_LIMIT = "the fit ran to its limit (losses capped or tied, or too few tail days): no figure"
_NO_RANGE = "too few resampled histories can be fitted: no range"


def gpd_fit(excess: npt.ArrayLike) -> tuple[float, float]:
    """Maximum-likelihood ``(xi, beta)`` of a generalised Pareto distribution for ``excess``.

    ``excess`` holds the amounts by which losses exceed the threshold (zero or more, not all
    zero). The search starts from the probability-weighted moments of Hosking and Wallis (1987)
    and keeps ``xi`` between -0.5 and 2: below -0.5 the likelihood has no regular maximum (Smith
    1985), and above 2 the search is only chasing excesses tied at zero. A result at either
    limit, or with ``beta`` under a millionth of the largest excess, is not a fit and should
    not be used: the excesses end at a ceiling, many of them are zero, or they are too few to
    tell.
    """
    x = np.sort(np.asarray(excess, dtype=np.float64))
    if x.ndim != 1 or x.size < 2 or x[0] < 0 or x[-1] <= 0 or not np.isfinite(x).all():
        raise ValueError("gpd_fit: excess must be at least two finite numbers >= 0, not all zero")
    a0 = float(x.mean())
    a1 = float((x * (1 - (np.arange(1, x.size + 1) - 0.35) / x.size)).mean())
    xi0 = float(np.clip(2 - a0 / (a0 - 2 * a1), -0.4, 0.9)) if a0 > 2 * a1 else 0.1
    beta0 = max(a0 * (1 - xi0), -1.1 * xi0 * float(x[-1]))  # the largest excess must be possible
    best = minimize(
        lambda p: _nll(float(p[0]), float(np.exp(p[1])), x),
        np.array([xi0, np.log(beta0)]),
        method="Nelder-Mead",
        options={"xatol": 1e-6, "fatol": 1e-9},
    )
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

    - ``exceedances``: how many days are fitted (the largest losses). ``threshold``: the next
      largest loss, which they are measured from. ``events``: how many separate events the
      fitted days form (days more than 5 apart).
    - ``xi``, ``beta``: the fitted shape and scale, with the range of ``xi`` (``xi_lo``,
      ``xi_hi``) over ``paths`` resampled histories, each with its own threshold and fit.
    - ``hill``: the Hill (1975) estimate of ``xi`` on the same days, as a cross-check. It only
      suits ``xi > 0`` and it is biased upwards when the threshold is too low; a wide gap to
      ``xi`` says the threshold matters, so read ``tail_thresholds``.

    ``note`` says when a figure is missing or weak. There is no fit under 5 events or when the
    threshold is not a loss. There is none either when more than 5% of the fitted days equal
    the threshold (a stop-loss level, rounded returns: tied days pull ``xi`` up, by up to
    about 0.1 even under the 5%), or when the
    search ends at a limit of ``xi`` (-0.5 or 2) or at a vanishing ``beta``: the losses stop at
    a ceiling, or the tail days are too few to tell, which happens mostly under about 30 of
    them and for thin tails. Under 20 events the fit is flagged. The range leaves out resampled
    histories that give no fit, and is not given when they are more than 2% of all. The 90th
    percentile threshold follows McNeil and Frey (2000); the limits, the 5% and the 2% are this
    tool's defaults. The range refits every history, which takes a few seconds on a 20-year run.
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
    if not _fits(loss[order], k):
        return out
    events = _events(np.sort(order[-k:]))
    out |= {"threshold": float(loss[order[-k - 1]]), "exceedances": k, "events": events}
    if events < MIN_EVENTS:
        return out
    fit = None if _tied(loss[order], k) else _fit(loss[order], k)
    if fit is None:
        return out | {"note": _AT_LIMIT}
    xi, beta, hill = fit
    note = "few tail events, read the range" if events < FEW_EVENTS else ""
    out |= {"xi": xi, "beta": beta, "hill": hill, "note": note}
    draws = _draws(loss, k, paths=paths, block=block, seed=seed)
    if draws is None:
        return out | {"note": _join(note, _NO_RANGE)}
    lo, hi = _range(draws[:, 1])
    return out | {"xi_lo": lo, "xi_hi": hi}


def tail_thresholds(
    returns: npt.ArrayLike, counts: tuple[int, ...] = (50, 100, 150, 200, 300)
) -> pl.DataFrame:
    """The tail fit at several numbers of exceedances: ``exceedances, threshold, events, xi, beta, hill, note``.

    The choice of threshold can move ``xi`` more than sampling error does (Coles 2001, "An
    Introduction to Statistical Modeling of Extreme Values", section 4.3). A shape that is
    stable across the rows can be trusted; one that drifts cannot, whatever its range says.
    A row follows the rules of ``tail_fit``: no fit under 5 events, with tied days or at a limit
    of the search, and a flag under 20 events. A count the run cannot support (no losses that deep) has no row.
    """
    loss = -_finite(returns)
    order = np.argsort(loss, kind="stable")
    rows = []
    for k in counts:
        if k < 2 or not _fits(loss[order], k):
            continue
        events = _events(np.sort(order[-k:]))
        enough = events >= MIN_EVENTS and not _tied(loss[order], k)
        fit = _fit(loss[order], k) if enough else None
        note = "not enough data" if events < MIN_EVENTS else _AT_LIMIT
        if fit is not None:
            note = "few tail events" if events < FEW_EVENTS else ""
        rows.append((k, float(loss[order[-k - 1]]), events, *(fit or (None, None, None)), note))
    schema = {
        "exceedances": pl.Int64,
        "threshold": pl.Float64,
        "events": pl.Int64,
        "xi": pl.Float64,
        "beta": pl.Float64,
        "hill": pl.Float64,
        "note": pl.String,
    }
    return pl.DataFrame(rows, schema=schema, orient="row")


def _draws(loss: Array, k: int, *, paths: int, block: float, seed: int) -> Array | None:
    """``(threshold, xi, beta)`` of each resampled history; None if too few of them give a fit."""
    rows = []
    for idx in stationary_bootstrap(loss.size, paths=paths, block=block, seed=seed):
        resampled = np.sort(loss[idx])
        if _fits(resampled, k) and (draw := _fit(resampled, k)) is not None:
            rows.append((resampled[-k - 1], draw[0], draw[1]))
    return np.array(rows) if len(rows) >= MIN_PATHS * paths else None


def _join(*notes: str) -> str:
    return "; ".join(filter(None, notes))


def _nll(xi: float, beta: float, x: Array) -> float:
    """Negative log-likelihood of excesses ``x`` (sorted ascending); infinite outside the model."""
    if not XI_FLOOR <= xi <= XI_CEILING or not 0 < beta < np.inf:
        return float("inf")
    if abs(xi) < 1e-8:  # the exponential limit
        return float(x.size * np.log(beta) + x.sum() / beta)
    with np.errstate(over="ignore"):
        z = 1 + xi * x / beta
    if z[-1] <= 0 or not np.isfinite(z[-1]):  # a negative xi caps the excess at beta / -xi
        return float("inf")
    return float(x.size * np.log(beta) + (1 + 1 / xi) * np.log(z).sum())


def _fits(ordered: Array, k: int) -> bool:
    """Whether the ``k`` largest of losses sorted ascending sit above a threshold that is a loss."""
    return k < ordered.size and ordered[-k - 1] > 0 and ordered[-1] > ordered[-k - 1]


def _tied(ordered: Array, k: int) -> bool:
    """Whether too many of the ``k`` largest losses sit at the threshold for a fit to mean anything.

    A day counts when its excess is under a millionth of the largest one, so that a stop level
    computed from prices, which differs in the last digits from day to day, is still a tie.
    """
    excess = ordered[-k:] - ordered[-k - 1]
    return bool((excess <= 1e-6 * excess[-1]).mean() > MAX_TIED)


def _fit(ordered: Array, k: int) -> tuple[float, float, float] | None:
    """``(xi, beta, hill)`` from the ``k`` largest of losses sorted ascending; None if not a fit."""
    threshold = ordered[-k - 1]
    xi, beta = gpd_fit(ordered[-k:] - threshold)
    inside = XI_FLOOR + 1e-3 < xi < XI_CEILING - 1e-3
    if not inside or beta < 1e-6 * (ordered[-1] - threshold):
        return None
    return xi, beta, float(np.log(ordered[-k:] / threshold).mean())
