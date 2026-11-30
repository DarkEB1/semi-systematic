"""tail_levels: losses beyond the data, read from the tail fit of ``tail``.

``tail_risk`` gives value at risk and expected shortfall at far levels, ``future_worst`` the worst
day of the coming year. Both extend the generalised Pareto fit of ``tail_fit`` past the worst day
of the run, keep its notes and its gates, and give no figure for an event rarer than once in ten
times the length of the run (ADR-0017).
"""

from __future__ import annotations

import numpy as np
import numpy.typing as npt
import polars as pl
from scipy.optimize import minimize_scalar

from backtest.risk import _finite, _range, var_es
from backtest.tail import (
    _NO_RANGE,
    XI_CEILING,
    XI_FLOOR,
    _draws,
    _join,
    _nll,
    tail_fit,
)

Array = npt.NDArray[np.float64]

REACH = 10  # no figure for an event rarer than once in this many times the length of the run

_TOO_FAR = "beyond ten times the length of the run: no figure"
_TOO_NEAR = "inside the threshold of the fit: no figure"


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
      or more (an infinite mean), and the upper end of its range when over 5% of the
      resampled histories have such a shape.
    - ``empirical_var``, ``empirical_es``, ``normal_var``, ``normal_es``: the figures of
      ``var_es`` at the same level, for comparison. The empirical ones are missing under five
      separate tail events; the normal ones are a yardstick, never a risk figure.
    - ``var_xi_0.25``, ``var_xi_0.33``: the value at risk with the shape fixed at each value of
      ``reference`` and only the scale fitted. A fitted ``xi`` is uncertain and reads low on
      returns whose volatility clusters; these two are what a tail like a Student t with 4 or 3
      degrees of freedom gives from the same threshold. The two values are this tool's choice;
      a value must lie between -0.5 and 2, the limits of the fit.

    The notes of ``tail_fit`` apply to every row. A level rarer than once in ten times the
    length of the run has no fitted figure (the factor is this tool's default), nor has a level
    the threshold already exceeds. The ranges cover the truth less often than 90% at the far
    levels, also on independent returns: read them as the least uncertainty there is.
    """
    if not all(XI_FLOOR <= ref <= XI_CEILING for ref in reference):
        raise ValueError("tail_risk: a reference shape must lie between -0.5 and 2")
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
        # the chance of passing the level once past u; rounded so that a level at the threshold
        # or at the reach is decided by its value and not by the last digit of a division
        ratio = round((1 - level) * n / k, 9) if k else 1.0
        if fit and ratio >= 1:
            row["note"] = _join(note, _TOO_NEAR)
        elif fit and round(1 / (1 - level), 6) > REACH * n:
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
    names = ("level", "empirical_var", "empirical_es", "normal_var", "normal_es", *_GPD)
    schema = dict.fromkeys((*names, *(f"var_xi_{ref:g}" for ref in reference)), pl.Float64)
    return pl.DataFrame(rows, schema={**schema, "note": pl.String})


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
    if horizon < 1:
        raise ValueError("future_worst: horizon must be at least one day")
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
        ratio = round(
            -np.log(q) * n / (k * horizon), 9
        )  # what the largest of the horizon stays under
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


def _var_es(
    ratio: Array | float, u: Array | float, xi: Array | float, beta: Array | float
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
