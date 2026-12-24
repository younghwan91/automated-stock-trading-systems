"""Metrics against values worked out by hand."""

import numpy as np
import pandas as pd
import pytest

from asts.metrics import compute_metrics


def test_metrics_on_a_known_curve():
    idx = pd.to_datetime(["2020-01-01", "2020-01-02", "2020-01-03", "2020-01-06", "2020-12-31"])
    eq = pd.DataFrame({"total_equity": [100.0, 110.0, 88.0, 99.0, 121.0],
                       "open_positions": [0, 1, 2, 0, 0]}, index=idx)
    m = compute_metrics(eq, [])
    returns = np.array([0.10, -0.20, 0.125, 121 / 99 - 1])
    assert m.total_return_pct == 21.0
    assert m.max_drawdown_pct == -20.0
    assert m.longest_drawdown_days == 364          # from the 110 peak to the recovery
    assert m.exposure_pct == 40.0
    assert m.cagr_pct == pytest.approx((1.21 ** (365.25 / 365) - 1) * 100, abs=0.01)
    assert m.volatility_pct == pytest.approx(returns.std(ddof=1) * np.sqrt(252) * 100, abs=0.01)
    assert m.sharpe == pytest.approx(returns.mean() / returns.std(ddof=1) * np.sqrt(252), abs=0.01)
