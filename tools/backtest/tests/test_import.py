"""backtest: tests run without the repository, the bucket or .env."""

from __future__ import annotations

import backtest


def test_import() -> None:
    assert backtest.__version__ == "0.13.0"
    assert set(backtest.__all__) >= {
        "Cash",
        "Instrument",
        "Market",
        "evaluate",
        "load_scores",
        "ras_lower_bounds",
        "BorrowCost",
        "var_es",
        "drawdowns",
        "shape",
        "by_regime",
        "vol_regimes",
        "worst_days",
        "exposure",
        "tail_fit",
        "tail_risk",
        "tail_stability",
        "tail_holdout",
        "tail_diagnostics",
        "future_worst",
    }
    for name in backtest.__all__:
        assert hasattr(backtest, name)
