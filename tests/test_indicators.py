import numpy as np
import pandas as pd
import pytest

from asts import indicators as ind


@pytest.fixture
def close():
    return pd.Series([10, 11, 12, 11, 13, 14, 13, 15, 16, 15, 17, 18], dtype=float)


def test_sma_basic(close):
    s = ind.sma(close, 3)
    assert np.isnan(s.iloc[1])
    assert s.iloc[2] == pytest.approx((10 + 11 + 12) / 3)


def test_roc(close):
    r = ind.roc(close, 2)
    assert r.iloc[2] == pytest.approx((12 / 10 - 1) * 100)


def test_rsi_bounds(close):
    r = ind.rsi(close, 3).dropna()
    assert ((r >= 0) & (r <= 100)).all()


def test_rsi_all_gains_is_100():
    up = pd.Series(np.arange(1, 30, dtype=float))
    r = ind.rsi(up, 3).dropna()
    assert r.iloc[-1] == pytest.approx(100.0)


def test_atr_positive():
    n = 40
    high = pd.Series(np.linspace(10, 20, n) + 0.5)
    low = pd.Series(np.linspace(10, 20, n) - 0.5)
    cl = pd.Series(np.linspace(10, 20, n))
    a = ind.atr(high, low, cl, 14).dropna()
    assert (a > 0).all()


def test_adx_range():
    n = 60
    rng = np.random.default_rng(0)
    cl = pd.Series(100 + np.cumsum(rng.normal(0, 1, n)))
    high = cl + 1
    low = cl - 1
    a = ind.adx(high, low, cl, 7).dropna()
    assert ((a >= 0) & (a <= 100)).all()


def test_historic_volatility_positive():
    rng = np.random.default_rng(1)
    cl = pd.Series(100 * np.exp(np.cumsum(rng.normal(0, 0.01, 200))))
    hv = ind.historic_volatility(cl, 100).dropna()
    assert (hv > 0).all()


def test_wilder_values_by_hand():
    """Period 2 (alpha 1/2), seeded with the first value."""
    close = pd.Series([10.0, 12.0, 11.0, 13.0])
    # gains 2, 0, 2 -> 2, 1, 1.5; losses 0, 1, 0 -> 0, 0.5, 0.25
    assert ind.rsi(close, 2).iloc[-1] == pytest.approx(100 - 100 / (1 + 1.5 / 0.25))
    # true ranges 2, 3, 2, 3 (previous close included) -> 2, 2.5, 2.25, 2.625
    assert ind.atr(close + 1, close - 1, close, 2).iloc[-1] == pytest.approx(2.625)


def test_adx_of_a_one_way_trend_is_100():
    close = pd.Series(np.arange(1.0, 200.0))
    assert ind.adx(close + 1, close - 1, close, 7).iloc[-1] == pytest.approx(100.0)


def test_historic_volatility_is_annualised_percent():
    log_returns = np.tile([0.01, -0.01], 60)
    close = pd.Series(100 * np.exp(np.concatenate([[0.0], np.cumsum(log_returns)])))
    expected = np.std(log_returns[-100:], ddof=1) * np.sqrt(252) * 100
    assert ind.historic_volatility(close, 100).iloc[-1] == pytest.approx(expected)


def test_adx_with_movement_both_ways_by_hand():
    high = pd.Series([10.0, 12.0, 12.0, 13.0])
    low = pd.Series([8.0, 9.0, 7.0, 9.0])
    # +DM 0, 2, 0, 1 -> 0, 1, 0.5, 0.75; -DM 0, 0, 2, 0 -> 0, 0, 1, 0.5
    # DX 0, 100, 33.3, 20 -> ADX 0, 50, 41.7, 30.8
    assert ind.adx(high, low, (high + low) / 2, 2).iloc[-1] == pytest.approx(30.8333, abs=1e-4)
