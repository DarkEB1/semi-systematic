"""tail_checks: whether the tail fit of ``tail`` can be trusted on this run.

A tail fit assumes the run is one regime: bad days arrive at a steady rate and their sizes come
from one distribution. ``tail_stability`` shows whether that holds across consecutive parts of
the run, ``tail_holdout`` whether a fit on the first part of the run held on the rest, and
``tail_diagnostics`` gives the tables of the three standard plots. They
describe; none tests. Bad days cluster, so a count that looks unusual for independent days is
less unusual than it seems (ADR-0017).
"""

from __future__ import annotations

import numpy as np
import numpy.typing as npt
import polars as pl
from scipy.stats import binom

from backtest.risk import _finite
from backtest.tail import _NO_RANGE, _fits, _join, tail_fit
from backtest.tail_levels import _var_es, tail_risk


def tail_stability(
    returns: npt.ArrayLike,
    *,
    parts: int = 2,
    share: float = 0.10,
    periods_per_year: float = 252.0,
) -> pl.DataFrame:
    """The tail in each of ``parts`` consecutive pieces of the run, one row per piece.

    ``part, start, end, days, exceedances, per_year, xi, note``. ``exceedances`` counts the days
    of the piece whose loss is beyond the threshold of the whole run (the one ``tail_fit`` uses),
    and ``per_year`` is that count per ``periods_per_year`` days. ``xi`` is the shape fitted to
    the piece alone, at its own threshold, under the rules of ``tail_fit``: ``note`` says
    why it is missing, or that it rests on under 20 separate events. ``exceedances`` and
    ``per_year`` are missing when the whole run has no threshold to count from.

    A tail fit pools the whole run. If the bad days sit mostly in one piece, or the shape differs
    from piece to piece, the pooled figure describes neither (the first step of any tail
    analysis is to check that the data are stationary: Embrechts, Kluppelberg and Mikosch
    1997, chapter 6). The pieces are equal in length; the last takes the remainder.
    """
    r = _finite(returns)
    if not 2 <= parts <= r.size // 2:
        raise ValueError("tail_stability: parts must be at least 2 and leave two days per part")
    loss = np.sort(-r)
    k = max(2, int(np.ceil(round(r.size * share, 9))))
    threshold = float(loss[-k - 1]) if _fits(loss, k) else None
    edges = [r.size // parts * i for i in range(parts)] + [r.size]
    rows = []
    for i, (start, end) in enumerate(zip(edges[:-1], edges[1:], strict=True)):
        piece = r[start:end]
        beyond = int((-piece > threshold).sum()) if threshold is not None else None
        fit = tail_fit(piece, share=share, paths=1)
        rows.append(
            {
                "part": i + 1,
                "start": start,
                "end": end - 1,
                "days": piece.size,
                "exceedances": beyond,
                "per_year": None if beyond is None else beyond / piece.size * periods_per_year,
                "xi": fit["xi"],
                "note": _note(fit["note"]),
            }
        )
    schema = {
        "part": pl.Int64,
        "start": pl.Int64,
        "end": pl.Int64,
        "days": pl.Int64,
        "exceedances": pl.Int64,
        "per_year": pl.Float64,
        "xi": pl.Float64,
        "note": pl.String,
    }
    return pl.DataFrame(rows, schema=schema)


def tail_holdout(
    returns: npt.ArrayLike, *, level: float = 0.99, share: float = 0.10, train: float = 0.5
) -> dict[str, float | int | str | None]:
    """Fit the tail on the first ``train`` share of the run and count breaches on the rest.

    - ``var``: the value at risk at ``level`` from the tail fit of the first part (``tail_risk``).
    - ``test_days``, ``expected``: the days held out, and how many of them should lose more than
      ``var`` if it were right: ``test_days * (1 - level)``.
    - ``breaches``: how many did.
    - ``chance_of_as_many``: the chance of at least that many breaches if each held-out day had
      a ``1 - level`` chance of one, independently (the count of Kupiec 1995, "Techniques for
      Verifying the Accuracy of Risk Measurement Models"). Breaches cluster, so a small value is
      weaker evidence than it looks; a large count still says the first part understated the
      risk of the second.

    When the first part gives no fit, or ``level`` is out of its reach or inside its
    threshold, ``var`` and the figures after it are missing and ``note`` says why. A ``var``
    that rests on under 20 separate events is flagged.
    """
    r = _finite(returns)
    cut = int(round(r.size * train, 9))
    if not 2 <= cut <= r.size - 1:
        raise ValueError("tail_holdout: train must leave at least two days to fit and one to test")
    row = tail_risk(r[:cut], levels=(level,), share=share, reference=(), paths=1).row(0, named=True)
    test = -r[cut:]
    out: dict[str, float | int | str | None] = {
        "train_days": cut,
        "test_days": test.size,
        "var": row["gpd_var"],
        "expected": None,
        "breaches": None,
        "chance_of_as_many": None,
        "note": _note(row["note"]),
    }
    if row["gpd_var"] is None:
        return out
    breaches = int((test > row["gpd_var"]).sum())
    return out | {
        "expected": test.size * (1 - level),
        "breaches": breaches,
        "chance_of_as_many": float(binom.sf(breaches - 1, test.size, 1 - level)),
    }


def tail_diagnostics(returns: npt.ArrayLike, *, share: float = 0.10) -> dict[str, pl.DataFrame]:
    """Three tables to plot against the tail fit, and the fit itself: a fit they contradict is wrong.

    - ``"fit"``: one row with ``threshold, exceedances, events, xi, beta, note`` of ``tail_fit``.
    - ``"mean_excess"``: ``threshold, mean_excess, count``. For each threshold among the worst
      ``2 * exceedances`` days, the mean amount by which the ``count`` larger losses exceed it
      (at least five), one row per distinct threshold. Plotted against the threshold, a rising straight line is a heavy tail
      (slope ``xi / (1 - xi)``), a flat one an exponential tail, a falling one a bounded tail.
      The fit is sound from the threshold where the line becomes straight.
    - ``"survival"``: ``loss, share_beyond, fitted`` for the fitted days: the share of days with
      a loss at least that large, in the run and under the fit. On two log scales a power tail
      is a straight line, and the fitted curve should run through the points.
    - ``"quantiles"``: ``fitted, observed``: each fitted day against the loss the fit expects at
      its rank. Points off the diagonal at the top say the fit misses the largest losses.

    The three are the standard graphical checks of a tail fit (Embrechts, Kluppelberg and
    Mikosch 1997, section 6.2; Coles 2001, section 4.3). ``fitted`` is missing and
    ``"quantiles"`` is empty when ``tail_fit`` gives no fit; the two other tables need only a
    threshold that is a loss.
    """
    r = _finite(returns)
    loss, n = np.sort(-r), r.size
    base = tail_fit(r, share=share, paths=1)
    k = int(base["exceedances"] or 0)
    fit = {c: [base[c]] for c in ("threshold", "exceedances", "events", "xi", "beta")}
    out = {"fit": pl.DataFrame(fit | {"note": [_note(base["note"])]}, schema=_FIT)}
    rows = []
    for count in range(min(2 * k, n - 1), 4, -1):  # the threshold is the next loss down
        u = float(loss[-count - 1])
        if u > 0 and loss[-count] > u:  # a loss, and one every counted day is beyond
            rows.append((u, float(loss[-count:].mean() - u), count))
    out["mean_excess"] = pl.DataFrame(rows, schema=_MEAN_EXCESS, orient="row")
    top = loss[-k:] if k else loss[:0]
    beyond = (n - np.searchsorted(loss, top, side="left")) / n  # days with a loss at least as large
    fitted: list[float | None] = [None] * k
    quantiles = pl.DataFrame(schema=_QUANTILES)
    if base["xi"] is not None:
        u, xi, beta = float(base["threshold"]), float(base["xi"]), float(base["beta"])  # type: ignore[arg-type]
        z = np.maximum(1 + xi * (top - u) / beta, 0.0)
        tail = np.exp(-(top - u) / beta) if abs(xi) < 1e-8 else z ** (-1 / xi)
        fitted = (k / n * tail).tolist()
        rank = (np.arange(1, k + 1) - 0.5) / k
        expected = _var_es(1 - rank, u, np.full(k, xi), beta)[0]
        quantiles = pl.DataFrame({"fitted": expected, "observed": top}, schema=_QUANTILES)
    out["survival"] = pl.DataFrame(
        {"loss": top, "share_beyond": beyond, "fitted": fitted}, schema=_SURVIVAL
    )
    return out | {"quantiles": quantiles}


_FIT = {
    "threshold": pl.Float64,
    "exceedances": pl.Int64,
    "events": pl.Int64,
    "xi": pl.Float64,
    "beta": pl.Float64,
    "note": pl.String,
}
_MEAN_EXCESS = {"threshold": pl.Float64, "mean_excess": pl.Float64, "count": pl.Int64}
_SURVIVAL = {"loss": pl.Float64, "share_beyond": pl.Float64, "fitted": pl.Float64}
_QUANTILES = {"fitted": pl.Float64, "observed": pl.Float64}


def _note(note: object) -> str:
    """A note of ``tail_fit`` or ``tail_risk`` without what concerns their ranges: none is given here."""
    kept = [part.replace(", read the range", "") for part in str(note).split("; ")]
    return _join(*(part for part in kept if part != _NO_RANGE))
