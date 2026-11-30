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
from scipy.optimize import minimize, minimize_scalar

from backtest.risk import (
    FEW_EVENTS,
    MIN_EVENTS,
    _events,
    _finite,
    _range,
    stationary_bootstrap,
    var_es,
)

Array = npt.NDArray[np.float64]

XI_FLOOR = -0.5  # below this the likelihood fit is not regular (Smith 1985); the search stops here
XI_CEILING = 2.0  # from 1 the mean loss is infinite; beyond this the search is chasing ties
MIN_PATHS = 0.98  # a range needs this share of the resampled histories to give a fit
REACH = 10  # no figure for an event rarer than once in this many times the length of the run
MAX_TIED = 0.05  # more than this share of the fitted days equal to the threshold: no fit

_AT_LIMIT = "the fit ran to its limit (losses capped or tied, or too few tail days): no figure"
_NO_RANGE = "too few resampled histories can be fitted: no range"
_TOO_FAR = "beyond ten times the length of the run: no figure"
_TOO_NEAR = "inside the threshold of the fit: no figure"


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


def tail_risk(
    returns: npt.ArrayLike,
    levels: tuple[float, ...] = (0.975, 0.99, 0.999),
    *,
    share: float = 0.10,
    reference: tuple[float, ...] = (0.25, 0.33),
    paths: int = 2000,
    block: float = 21.0,
    seed: int = 0,
) -> pl.DataFrame:
    """One-day value at risk and expected shortfall from the tail fit, one row per level.

    - ``gpd_var``, ``gpd_es``: from the fit of ``tail_fit`` (McNeil and Frey 2000, section 2:
      ``var = u + beta / xi * (((1 - level) * n / k) ** -xi - 1)`` and
      ``es = (var + beta - xi * u) / (1 - xi)``), with their ranges. Unlike the empirical
      figures they can exceed the worst day of the run. ``gpd_es`` is missing when ``xi`` is 1
      or more (an infinite mean).
    - ``empirical_var``, ``empirical_es``, ``normal_var``, ``normal_es``: the figures of
      ``var_es`` at the same level, for comparison. The empirical ones are missing under five
      separate tail events; the normal ones are a yardstick, never a risk figure.
    - ``var_xi_0.25``, ``var_xi_0.33``: the value at risk with the shape fixed at each value of
      ``reference`` and only the scale fitted. A fitted ``xi`` is uncertain and reads low on
      returns whose volatility clusters; these two are what a tail like a Student t with 4 or 3
      degrees of freedom gives from the same threshold. The two values are this tool's choice.

    The notes of ``tail_fit`` apply to every row. A level rarer than once in ten times the
    length of the run has no fitted figure (the factor is this tool's default), nor has a level
    the threshold already exceeds. The ranges cover the truth less often than 90% at the far
    levels, also on independent returns: read them as the least uncertainty there is.
    """
    r = _finite(returns)
    loss = np.sort(-r)
    base = _base(r, share)
    n, k, fit, note = loss.size, base[0], base[1], base[2]
    draws = _draws(-r, k, paths=paths, block=block, seed=seed) if fit else None
    rows = []
    for level, plain in zip(levels, var_es(r, levels, paths=1).iter_rows(named=True), strict=True):
        row: dict[str, float | str | None] = {
            "level": level,
            "empirical_var": plain["var"],
            "empirical_es": plain["es"],
            "normal_var": plain["normal_var"],
            "normal_es": plain["normal_es"],
        }
        row |= dict.fromkeys(_GPD)
        row |= {f"var_xi_{ref:g}": None for ref in reference}
        row["note"] = note
        ratio = (1 - level) * n / k if k else 1.0  # chance of passing the level, once past u
        if fit and ratio >= 1:
            row["note"] = _join(note, _TOO_NEAR)
        elif fit and 1 / (1 - level) > REACH * n:
            row["note"] = _join(note, _TOO_FAR)
        elif fit:
            u, (xi, beta) = float(loss[-k - 1]), fit
            row["gpd_var"], row["gpd_es"] = (_number(v) for v in _var_es(ratio, u, xi, beta))
            for ref in reference:
                scale = _scale(loss[-k:] - u, ref)
                row[f"var_xi_{ref:g}"] = _number(_var_es(ratio, u, ref, scale)[0])
            if draws is None:
                row["note"] = _join(note, _NO_RANGE)
            else:
                var, es = _var_es(ratio, draws[:, 0], draws[:, 1], draws[:, 2])
                row["gpd_var_lo"], row["gpd_var_hi"] = (_number(v) for v in _range(var))
                row["gpd_es_lo"], row["gpd_es_hi"] = (_number(v) for v in _ends(es))
        rows.append(row)
    return pl.DataFrame(rows, schema_overrides={c: pl.Float64 for c in rows[0] if c != "note"})


def future_worst(
    returns: npt.ArrayLike,
    *,
    horizon: int = 252,
    share: float = 0.10,
    paths: int = 2000,
    block: float = 21.0,
    seed: int = 0,
) -> dict[str, float | str | None]:
    """How bad the worst day of the next ``horizon`` days may be, against the worst day so far.

    - ``worst_day``: the largest one-day loss of the run.
    - ``chance_of_new_worst``: ``horizon / (n + horizon)``, the chance that the next ``horizon``
      days hold a loss larger than any of the ``n`` days of the run. It needs no model: if days
      are exchangeable, each is equally likely to hold the record (Embrechts, Kluppelberg and
      Mikosch 1997, chapter 6, on records).
    - ``median``, ``p95``: the median and the 95th percentile of the largest loss over the next
      ``horizon`` days, with their ranges, when tail days arrive at the rate seen in the run and
      their sizes follow the fit of ``tail_fit`` (the Poisson-GPD model: Embrechts, Kluppelberg
      and Mikosch 1997, section 6.5; Coles 2001, section 4.3.3).

    The notes of ``tail_fit`` apply. A percentile that amounts to an event rarer than once in ten
    times the length of the run has no figure, nor has one below the threshold of the fit (a
    horizon of a few days). All of it assumes the future is like the run:
    the same volatility and the same rate of bad days.
    """
    r = _finite(returns)
    loss = np.sort(-r)
    k, fit, note = _base(r, share)
    n = loss.size
    out: dict[str, float | str | None] = {
        "worst_day": float(loss[-1]),
        "chance_of_new_worst": horizon / (n + horizon),
    }
    out |= dict.fromkeys(("median", "median_lo", "median_hi", "p95", "p95_lo", "p95_hi"))
    out["note"] = note
    if fit is None:
        return out
    u, (xi, beta) = float(loss[-k - 1]), fit
    draws = _draws(-r, k, paths=paths, block=block, seed=seed)
    if draws is None:
        out["note"] = _join(note, _NO_RANGE)
    for name, q in (("median", 0.5), ("p95", 0.95)):
        ratio = -np.log(q) * n / (k * horizon)  # the level the largest of the horizon stays under
        if ratio >= 1 or horizon / -np.log(q) > REACH * n:
            out["note"] = _join(str(out["note"]), f"{name} {_TOO_NEAR if ratio >= 1 else _TOO_FAR}")
            continue
        out[name] = _number(_var_es(ratio, u, xi, beta)[0])
        if draws is not None:
            lo, hi = _range(_var_es(ratio, draws[:, 0], draws[:, 1], draws[:, 2])[0])
            out[f"{name}_lo"], out[f"{name}_hi"] = _number(lo), _number(hi)
    return out


_GPD = ("gpd_var", "gpd_var_lo", "gpd_var_hi", "gpd_es", "gpd_es_lo", "gpd_es_hi")


def _base(returns: Array, share: float) -> tuple[int, tuple[float, float] | None, str]:
    """``(exceedances, (xi, beta) or None, note)`` of the fit of ``tail_fit``, without its range."""
    base = tail_fit(returns, share=share, paths=1)
    note = str(base["note"]).replace(_NO_RANGE, "").strip("; ")
    k = int(base["exceedances"] or 0)
    if base["xi"] is None:
        return k, None, note
    return k, (float(base["xi"]), float(base["beta"])), note  # type: ignore[arg-type]


def _draws(loss: Array, k: int, *, paths: int, block: float, seed: int) -> Array | None:
    """``(threshold, xi, beta)`` of each resampled history; None if too few of them give a fit."""
    rows = []
    for idx in stationary_bootstrap(loss.size, paths=paths, block=block, seed=seed):
        resampled = np.sort(loss[idx])
        if _fits(resampled, k) and (draw := _fit(resampled, k)) is not None:
            rows.append((resampled[-k - 1], draw[0], draw[1]))
    return np.array(rows) if len(rows) >= MIN_PATHS * paths else None


def _var_es(
    ratio: float, u: Array | float, xi: Array | float, beta: Array | float
) -> tuple[Array, Array]:
    """The loss passed with chance ``ratio`` once past ``u``, and the mean loss beyond it."""
    xi = np.asarray(xi, dtype=np.float64)
    flat = np.abs(xi) < 1e-8
    safe = np.where(flat, 1.0, xi)
    growth = np.where(flat, -np.log(ratio), np.expm1(-safe * np.log(ratio)) / safe)
    var = np.asarray(u + beta * growth, dtype=np.float64)
    with np.errstate(divide="ignore", invalid="ignore"):
        es = np.where(xi < 1, (var + beta - xi * u) / (1 - xi), np.inf)
    return var, np.asarray(es, dtype=np.float64)


def _scale(excess: Array, xi: float) -> float:
    """The maximum-likelihood ``beta`` of the excesses (sorted ascending) when ``xi`` is given."""
    centre = float(np.log(excess.mean()))
    best = minimize_scalar(
        lambda b: _nll(xi, float(np.exp(b)), excess),
        bounds=(centre - 10, centre + 10),
        method="bounded",
    )
    return float(np.exp(best.x))


def _ends(draws: Array) -> tuple[float, float]:
    """``_range`` for draws that may be infinite (a history with no mean): no interpolation."""
    if np.isfinite(draws).all():
        return _range(draws)
    ordered = np.sort(draws)
    last = ordered.size - 1
    return float(ordered[int(0.05 * last)]), float(ordered[int(np.ceil(0.95 * last))])


def _number(value: float | Array) -> float | None:
    return float(value) if np.isfinite(value) else None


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
