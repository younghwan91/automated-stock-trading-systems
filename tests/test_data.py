"""Input frames: feature preparation and the synthetic generator."""

import numpy as np
import pandas as pd
import pytest

from asts.data.features import compute_features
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


@pytest.mark.parametrize("seed", [0, 1, 2])
def test_stocks_do_not_share_the_index_shocks(seed):
    universe = make_universe(10, "2010-01-01", "2014-12-31", seed=seed)
    returns = pd.DataFrame({s: df["close"].pct_change() for s, df in universe.items()})
    corr = returns.corr()["SPY"].drop("SPY")
    assert corr.abs().max() < 0.2
