"""Input frames: feature preparation and the synthetic generator."""

import numpy as np
import pandas as pd
import pytest

from asts.data.features import compute_features, to_bars
from asts.data.synthetic import make_universe


@pytest.fixture
def frame():
    return make_universe(1, "2010-01-01", "2010-12-31", seed=1)["STK000"]


def test_rows_with_missing_prices_are_dropped(frame):
    frame.loc[frame.index[5], "close"] = np.nan
    out = compute_features(frame)
    assert len(out) == len(frame) - 1
    assert out["close"].notna().all()


def test_two_rows_for_one_date_are_rejected(frame):
    doubled = pd.concat([frame, frame.iloc[[3]]])
    with pytest.raises(ValueError, match="more than one row"):
        compute_features(doubled)


def test_every_feature_uses_the_window_in_its_name(frame):
    """A window of n bars has its first value on bar n - 1; one over changes, on bar n."""
    out = compute_features(frame)
    extra = {"rsi": 1, "hv": 1, "ret": 1, "roc": 1}
    features = [c for c in out.columns if c not in frame.columns]
    assert features
    for name in features:
        kind, window = name.rsplit("_", 1)
        first = int(np.argmax(out[name].notna().to_numpy()))
        assert first == int(window) - 1 + extra.get(kind, 0), name


def test_features_do_not_look_ahead(frame):
    whole, prefix = compute_features(frame), compute_features(frame.iloc[:230])
    pd.testing.assert_frame_equal(whole.iloc[:230], prefix, check_freq=False)


@pytest.mark.parametrize("seed", [0, 1, 2])
def test_stocks_do_not_share_the_index_shocks(seed):
    universe = make_universe(10, "2010-01-01", "2014-12-31", seed=seed)
    returns = pd.DataFrame({s: df["close"].pct_change() for s, df in universe.items()})
    corr = returns.corr()["SPY"].drop("SPY")
    assert corr.abs().max() < 0.2


@pytest.mark.parametrize("convert", [
    lambda index: index.strftime("%Y-%m-%d"),               # read_csv without parse_dates
    lambda index: pd.Index(index.date, dtype=object),
])
def test_text_and_date_indexes_work(frame, convert):
    expected = to_bars("X", compute_features(frame))
    frame.index = convert(frame.index)
    bars = to_bars("X", compute_features(frame))
    assert list(bars.dates) == list(expected.dates)
    np.testing.assert_array_equal(bars.sma_50, expected.sma_50)


def test_index_without_dates_is_rejected(frame):
    with pytest.raises(ValueError, match="indexed by date"):
        compute_features(frame.reset_index(drop=True))


def test_extra_columns_cannot_break_or_replace_the_bars(frame):
    frame["ticker"] = "X"
    frame["dates"] = 1.0
    bars = to_bars("X", compute_features(frame))
    assert (bars.symbol, bars.dates[0]) == ("X", frame.index[0].date())
